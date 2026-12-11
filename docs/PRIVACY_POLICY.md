# Privacy Policy — Enterprise Support Agent

**Effective Date:** December 11, 2026  
**Developer:** Md Aman Alam (`@amankhan1009`)  
**Repository:** https://github.com/Amankhan1009/customer-support-agent

---

## 1. Overview
**Enterprise Support Agent** is an AI-powered customer support workflow application running on the **Anna AI OS** platform (`anna.partners`). We respect your privacy and handle only the minimal data required to process support requests and preserve conversation state.

## 2. Information Processed
When you use the Enterprise Support Agent inside Anna:
- **Support Messages & Ticket Context:** Text you submit in the chat interface is processed by our LangGraph workflow and Anna's platform LLM runtime solely to classify your request, run domain diagnostics, and generate responses.
- **Conversation & Approval State:** Ticket IDs, conversation messages, and Human-in-the-Loop (`interrupt` / `resume`) review states are stored temporarily in Anna Persistent Storage (`anna.storage`) and local SQLite workflow checkpoints so you can resume paused workflows across turns.
- **No Unnecessary Personal Data Collection:** We do not collect payment card numbers, government IDs, or external tracking cookies.

## 3. How Data Is Used
Data processed by the app is used **strictly** to:
1. Route inquiries across Billing, Technical, Account, and General workflows.
2. Preserve multi-turn entity context and support ticket history.
3. Pause sensitive requests for human confirmation and resume the same thread upon approval.

We **do not** sell, rent, or trade your data to third parties, and we do not use your support messages for third-party advertising.

## 4. Data Retention & Deletion
- You may start new tickets or stop using the app at any time.
- Uninstalling the app from your Anna workspace removes access to app-scoped storage (`anna.storage`).
- Do not submit sensitive secrets, passwords, or real payment card numbers into demo/support prompts.

## 5. Third-Party Platform
When running on **Anna AI OS**, platform authentication, hosting, and model inference are governed by Anna’s platform terms and privacy policy (`https://anna.partners`).

## 6. Contact & Support
If you have privacy questions or data deletion requests, please open an issue on GitHub:  
https://github.com/Amankhan1009/customer-support-agent/issues
