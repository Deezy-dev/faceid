// Service Worker for Fake Camera Extension
// Cross-browser compatible - Chrome, Firefox, Edge
// Handles CSP-bypassing injection using scripting API
// Now includes subscription management

// Import browser polyfill if available (for Firefox compatibility)
try {
    if (typeof importScripts !== 'undefined') {
        importScripts('browser-polyfill.js');
    }
} catch (e) {
    // Polyfill already loaded or not needed
}

// Use unified browser API (chrome/browser)
const browserAPI = (typeof browser !== 'undefined') ? browser : chrome;

// Subscription system configuration
const SUBSCRIPTION_CONFIG = {
    SERVER_URL: 'http://localhost:5000', // Development server
    STORAGE_KEY_USER_ID: 'fce_user_id',
    STORAGE_KEY_ACCESS_STATUS: 'fce_access_status',
    STORAGE_KEY_ACTIVATION_KEY: 'fce_activation_key'
};

console.log('[FCE-SW] Service worker starting...');

// Track injected tabs to avoid duplicate injections
const injectedTabs = new Set();

// Subscription Management Functions
async function generateUserID() {
    // Generate a unique user ID using crypto API
    const array = new Uint8Array(16);
    crypto.getRandomValues(array);
    return Array.from(array, byte => byte.toString(16).padStart(2, '0')).join('');
}

async function getUserID() {
    // Get or create user ID
    try {
        const result = await browserAPI.storage.local.get([SUBSCRIPTION_CONFIG.STORAGE_KEY_USER_ID]);
        let userID = result[SUBSCRIPTION_CONFIG.STORAGE_KEY_USER_ID];
        
        if (!userID) {
            userID = await generateUserID();
            await browserAPI.storage.local.set({ [SUBSCRIPTION_CONFIG.STORAGE_KEY_USER_ID]: userID });
            console.log('[FCE-SW] Generated new user ID:', userID);
            
            // Register user with server
            await registerUser(userID);
        }
        
        return userID;
    } catch (error) {
        console.log('[FCE-SW] Error getting user ID:', error);
        return null;
    }
}

async function registerUser(userID) {
    try {
        const response = await fetch(`${SUBSCRIPTION_CONFIG.SERVER_URL}/api/register`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ user_id: userID })
        });
        
        const data = await response.json();
        console.log('[FCE-SW] User registration result:', data);
        return data.success;
    } catch (error) {
        console.log('[FCE-SW] Error registering user:', error);
        return false;
    }
}

async function checkUserAccess(userID) {
    try {
        const response = await fetch(`${SUBSCRIPTION_CONFIG.SERVER_URL}/api/check_access?user_id=${userID}`);
        const data = await response.json();
        
        // Store access status in local storage
        await browserAPI.storage.local.set({ 
            [SUBSCRIPTION_CONFIG.STORAGE_KEY_ACCESS_STATUS]: data 
        });
        
        console.log('[FCE-SW] Access check result:', data);
        return data;
    } catch (error) {
        console.log('[FCE-SW] Error checking access:', error);
        return { has_access: false, reason: 'network_error' };
    }
}

async function requestActivationKey(userID) {
    try {
        const response = await fetch(`${SUBSCRIPTION_CONFIG.SERVER_URL}/api/request_key`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ user_id: userID })
        });
        
        const data = await response.json();
        console.log('[FCE-SW] Key request result:', data);
        return data;
    } catch (error) {
        console.log('[FCE-SW] Error requesting key:', error);
        return { success: false, message: 'Network error' };
    }
}

async function activateKey(userID, activationKey) {
    try {
        const response = await fetch(`${SUBSCRIPTION_CONFIG.SERVER_URL}/api/activate_key`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ 
                user_id: userID, 
                activation_key: activationKey 
            })
        });
        
        const data = await response.json();
        
        if (data.success) {
            // Store activation key locally
            await browserAPI.storage.local.set({ 
                [SUBSCRIPTION_CONFIG.STORAGE_KEY_ACTIVATION_KEY]: activationKey 
            });
            
            // Refresh access status
            await checkUserAccess(userID);
        }
        
        console.log('[FCE-SW] Key activation result:', data);
        return data;
    } catch (error) {
        console.log('[FCE-SW] Error activating key:', error);
        return { success: false, message: 'Network error' };
    }
}

// Listen for navigation to target websites
browserAPI.webNavigation.onCommitted.addListener(async (details) => {
    // Only inject on main frame navigation to target sites
    if (details.frameId !== 0) return;
    
    const url = details.url;
    const tabId = details.tabId;
    
    // Check if this is a target website
    const isTarget = url.includes('webcamtests.com') || 
                    url.includes('vfsglobal.com');
    
    if (!isTarget) return;
    
    console.log('[FCE-SW] Target website detected:', url);
    
    try {
        // Wait a moment for the page to stabilize
        await new Promise(resolve => setTimeout(resolve, 100));
        
        // ========== SUBSCRIPTION SYSTEM INTEGRATION ==========
        // Get or create user ID
        const userID = await getUserID();
        if (!userID) {
            console.log('[FCE-SW] Failed to get user ID, blocking extension');
            return;
        }
        
        // Check user access
        const accessInfo = await checkUserAccess(userID);
        console.log('[FCE-SW] User access status:', accessInfo);
        
        // First, set a global nonce for communication
        const nonce = `fce_sw_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;
        
        // Set global variables for the injected script
        await browserAPI.scripting.executeScript({
            target: { tabId: tabId },
            func: (nonce, userID, accessInfo) => { 
                window.__FCE_NONCE = nonce;
                window.__FCE_USER_ID = userID;
                window.__FCE_ACCESS_INFO = accessInfo;
            },
            args: [nonce, userID, accessInfo],
            world: 'MAIN'
        });
        
        // FIXED: Send the nonce and access info to content script with retry logic
        let messageSent = false;
        for (let retry = 0; retry < 3 && !messageSent; retry++) {
            try {
                await browserAPI.tabs.sendMessage(tabId, {
                    type: 'FCE_NONCE_UPDATE',
                    nonce: nonce,
                    userID: userID,
                    accessInfo: accessInfo,
                    attempt: retry + 1
                });
                messageSent = true;
            } catch (error) {
                console.log(`[FCE-SW] Message send attempt ${retry + 1} failed:`, error.message);
                if (retry < 2) {
                    await new Promise(resolve => setTimeout(resolve, 500 * (retry + 1)));
                }
            }
        }
        
        // Always inject the script - access control will be handled inside the extension
        await browserAPI.scripting.executeScript({
            target: { tabId: tabId },
            files: ['injected.js'],
            world: 'MAIN'
        });
        
        injectedTabs.add(tabId);
        console.log('[FCE-SW] Successfully injected with subscription system for tab:', tabId);
        console.log('[FCE-SW] User ID:', userID, 'Has Access:', accessInfo.has_access);
        
    } catch (error) {
        console.log('[FCE-SW] Injection failed for tab:', tabId, error);
    }
});

// FIXED: Enhanced message listener with robust error handling and retry logic
browserAPI.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (message.type === 'REQUEST_MAIN_WORLD_INJECTION') {
        const tabId = sender.tab?.id;
        
        if (!tabId) {
            console.log('[FCE-SW] No tab ID provided');
            sendResponse({ success: false, error: 'No tab ID' });
            return false;
        }
        
        // Handle injection asynchronously with proper error handling
        (async () => {
            try {
                console.log('[FCE-SW] Processing manual injection request for tab:', tabId);
                
                // First, set a global nonce for communication
                const nonce = `fce_manual_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;
                
                // Execute script injection with timeout protection
                await Promise.race([
                    browserAPI.scripting.executeScript({
                        target: { tabId: tabId },
                        func: (nonce) => { window.__FCE_NONCE = nonce; },
                        args: [nonce],
                        world: 'MAIN'
                    }),
                    new Promise((_, reject) => setTimeout(() => reject(new Error('Nonce injection timeout')), 5000))
                ]);
                
                // Send the nonce to content script with retry logic
                let nonceSent = false;
                for (let retry = 0; retry < 3 && !nonceSent; retry++) {
                    try {
                        await browserAPI.tabs.sendMessage(tabId, {
                            type: 'FCE_NONCE_UPDATE',
                            nonce: nonce,
                            attempt: retry + 1
                        });
                        nonceSent = true;
                    } catch (error) {
                        console.log(`[FCE-SW] Nonce send attempt ${retry + 1} failed:`, error.message);
                        if (retry < 2) {
                            await new Promise(resolve => setTimeout(resolve, 1000 * (retry + 1)));
                        }
                    }
                }
                
                // Inject the main script with timeout protection
                await Promise.race([
                    browserAPI.scripting.executeScript({
                        target: { tabId: tabId },
                        files: ['injected.js'],
                        world: 'MAIN'
                    }),
                    new Promise((_, reject) => setTimeout(() => reject(new Error('Script injection timeout')), 10000))
                ]);
                
                injectedTabs.add(tabId);
                sendResponse({ 
                    success: true, 
                    nonceSent: nonceSent,
                    timestamp: Date.now()
                });
                console.log('[FCE-SW] Manual injection with unified nonce successful for tab:', tabId);
                
            } catch (error) {
                console.log('[FCE-SW] Manual injection failed for tab:', tabId, error.message);
                sendResponse({ 
                    success: false, 
                    error: error.message,
                    timestamp: Date.now()
                });
            }
        })();
        
        // Return true to indicate we will send a response asynchronously
        return true;
    }
    
    // ========== SUBSCRIPTION SYSTEM MESSAGE HANDLERS ==========
    if (message.type === 'REQUEST_ACTIVATION_KEY') {
        (async () => {
            try {
                const userID = await getUserID();
                if (!userID) {
                    sendResponse({ success: false, message: 'Failed to get user ID' });
                    return;
                }
                
                const result = await requestActivationKey(userID);
                sendResponse(result);
            } catch (error) {
                sendResponse({ success: false, message: error.message });
            }
        })();
        return true;
    }
    
    if (message.type === 'ACTIVATE_KEY') {
        (async () => {
            try {
                const userID = await getUserID();
                if (!userID) {
                    sendResponse({ success: false, message: 'Failed to get user ID' });
                    return;
                }
                
                const { activationKey } = message;
                if (!activationKey) {
                    sendResponse({ success: false, message: 'Activation key required' });
                    return;
                }
                
                const result = await activateKey(userID, activationKey);
                sendResponse(result);
            } catch (error) {
                sendResponse({ success: false, message: error.message });
            }
        })();
        return true;
    }
    
    if (message.type === 'CHECK_ACCESS') {
        (async () => {
            try {
                const userID = await getUserID();
                if (!userID) {
                    sendResponse({ has_access: false, reason: 'no_user_id' });
                    return;
                }
                
                const accessInfo = await checkUserAccess(userID);
                sendResponse(accessInfo);
            } catch (error) {
                sendResponse({ has_access: false, reason: 'error', error: error.message });
            }
        })();
        return true;
    }
    
    if (message.type === 'GET_USER_ID') {
        (async () => {
            try {
                const userID = await getUserID();
                sendResponse({ success: true, userID: userID });
            } catch (error) {
                sendResponse({ success: false, error: error.message });
            }
        })();
        return true;
    }
    
    if (message.type === 'VERIFY_ACCESS_IMMEDIATE') {
        (async () => {
            try {
                console.log('[FCE-SW] Immediate access verification requested');
                
                // Get or create user ID
                const userID = await getUserID();
                if (!userID) {
                    console.log('[FCE-SW] Failed to get user ID for immediate verification');
                    sendResponse({ 
                        success: false, 
                        userID: null,
                        accessInfo: { has_access: false, reason: 'no_user_id' }
                    });
                    return;
                }
                
                // Check user access
                const accessInfo = await checkUserAccess(userID);
                console.log('[FCE-SW] Immediate access check result:', accessInfo);
                
                sendResponse({ 
                    success: true, 
                    userID: userID,
                    accessInfo: accessInfo
                });
            } catch (error) {
                console.log('[FCE-SW] Error in immediate access verification:', error);
                sendResponse({ 
                    success: false, 
                    userID: null,
                    accessInfo: { has_access: false, reason: 'verification_error' }
                });
            }
        })();
        return true;
    }
    
    // Return false for unhandled message types
    return false;
});

// Clean up when tabs are closed
browserAPI.tabs.onRemoved.addListener((tabId) => {
    injectedTabs.delete(tabId);
});

// Handle extension startup/install
browserAPI.runtime.onStartup.addListener(() => {
    console.log('[FCE-SW] Extension startup');
    injectedTabs.clear();
});

browserAPI.runtime.onInstalled.addListener(() => {
    console.log('[FCE-SW] Extension installed/updated');
    injectedTabs.clear();
});

// Keep service worker alive for reliability
let keepAliveInterval;

function keepServiceWorkerAlive() {
    keepAliveInterval = setInterval(() => {
        // Simple operation to keep SW alive
        console.log('[FCE-SW] Keepalive ping');
    }, 20000); // Every 20 seconds
}

function stopKeepAlive() {
    if (keepAliveInterval) {
        clearInterval(keepAliveInterval);
        keepAliveInterval = null;
    }
}

// Start keepalive
keepServiceWorkerAlive();

// Handle SW termination
self.addEventListener('beforeunload', () => {
    stopKeepAlive();
});

console.log('[FCE-SW] Service worker initialized successfully');