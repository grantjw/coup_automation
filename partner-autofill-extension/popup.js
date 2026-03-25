document.getElementById("fillBtn").addEventListener("click", async () => {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  
    chrome.scripting.executeScript({
      target: { tabId: tab.id },
      function: () => {
        window.postMessage({ type: "AUTOFILL_JOIN_FORM" }, "*");
      }
    });
  });

  