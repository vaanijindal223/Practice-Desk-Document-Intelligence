"""Practice Desk Streamlit frontend — presentation and API calls only."""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from frontend.api_client import PracticeDeskApi  # noqa: E402

try:
    from streamlit_autorefresh import st_autorefresh
except ImportError:  # optional: manual refresh still works
    st_autorefresh = None

st.set_page_config(page_title="Practice Desk", page_icon="📄", layout="wide")
st.title("Practice Desk")
st.caption("Document intelligence for accounting practices")

PAGES = ["Dashboard", "Upload Documents", "Documents", "Chat", "Workspace Management", "Demo Guide"]
SUGGESTED_QUESTIONS = {
    "Juniper Transit": [
        "Who supplied our steel stock?",
        "Who supplied our timber?",
        "Who supplied our safety shoes?",
        "What GSTIN is listed for the timber supplier?",
    ],
    "Meridian Venue Works": [
        "Who supplied our steel?",
        "Who manufactured the steel?",
        "What GSTIN belongs to the manufacturer?",
    ],
    "Cedar Fulfilment": [
        "What is the claim deadline for a delayed temperature-controlled shipment?",
        "Does the service notice state a different deadline?",
    ],
}


def clear_chat_context() -> None:
    st.session_state.pop("chat_result", None)
    st.session_state.pop("selected_chat_document", None)


def api_from_session() -> PracticeDeskApi:
    return PracticeDeskApi(st.session_state.get("token"))


def show_error(exc: Exception) -> None:
    st.error(str(exc))


DEMO_CREDENTIAL_ROWS = [
    {"Email": "admin@juniper.demo", "Role": "Firm Owner", "Accessible Workspaces": "Juniper Transit and Meridian Venue Works"},
    {"Email": "accountant@juniper.demo", "Role": "Accountant", "Accessible Workspaces": "Juniper Transit"},
    {"Email": "client@juniper.demo", "Role": "Client", "Accessible Workspaces": "Juniper Transit"},
    {"Email": "accountant@meridian.demo", "Role": "Accountant", "Accessible Workspaces": "Meridian Venue Works"},
    {"Email": "admin@cedar.demo", "Role": "Firm Owner", "Accessible Workspaces": "Cedar Fulfilment"},
]


def _demo_password() -> str:
    for key in ("DEMO_PASSWORD", "PRACTICE_DEMO_PASSWORD"):
        try:
            value = st.secrets.get(key, "")
        except Exception:
            value = ""
        if value:
            return str(value).strip()
        value = os.getenv(key, "").strip()
        if value:
            return value
    local_path = Path(__file__).resolve().parent.parent / ".demo_credentials.local"
    if local_path.exists():
        for line in local_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line.startswith("DEMO_PASSWORD="):
                return line.split("=", 1)[1].strip()
    return ""


def _render_demo_credentials() -> None:
    with st.expander("Demo Credentials", expanded=True):
        st.caption("Use the following demo credentials to explore Practice Desk.")
        password = _demo_password()
        if password:
            st.markdown(f"**Shared demo password:** `{password}`")
        else:
            st.warning("Demo password is not configured. Set DEMO_PASSWORD in Streamlit secrets or environment variables.")
        st.table(DEMO_CREDENTIAL_ROWS)
        st.caption("These accounts are provided for demonstration purposes only and contain synthetic data.")


def auth_sidebar() -> PracticeDeskApi | None:
    with st.sidebar:
        st.header("Account")
        if "token" not in st.session_state:
            tab_login, tab_register = st.tabs(["Login", "Register"])
            with tab_login:
                with st.form("login_form"):
                    email = st.text_input("Email", key="login_email")
                    password = st.text_input("Password", type="password", key="login_password")
                    if st.form_submit_button("Login", use_container_width=True):
                        try:
                            result = PracticeDeskApi().login(email, password)
                            st.session_state.token = result["access_token"]
                            st.success("Signed in")
                            st.rerun()
                        except Exception as exc:
                            show_error(exc)
                _render_demo_credentials()
            with tab_register:
                with st.form("register_form"):
                    st.caption("Registration creates a new independent firm.")
                    r_email = st.text_input("Email", key="reg_email")
                    r_name = st.text_input("Full name", key="reg_name")
                    r_firm = st.text_input("Firm name (optional)")
                    r_password = st.text_input("Password", type="password", key="reg_password")
                    if st.form_submit_button("Create account", use_container_width=True):
                        try:
                            result = PracticeDeskApi().register(
                                r_email, r_name, r_password, r_firm or None
                            )
                            st.session_state.token = result["access_token"]
                            st.success("Account created")
                            st.rerun()
                        except Exception as exc:
                            show_error(exc)
            return None
        api = api_from_session()
        try:
            me = api.me()
        except Exception as exc:
            st.session_state.pop("token", None)
            show_error(exc)
            st.rerun()
            return None
        st.caption(f"Signed in as {me['full_name']}")
        roles = ", ".join(f["firm_name"] for f in me["firms"])
        st.caption(f"Firm: {roles}")
        role_names = ", ".join(sorted({f["role"] for f in me["firms"]})) or "none"
        st.caption(f"Role: {role_names}")
        st.session_state.me = me
        if st.button("Logout", use_container_width=True):
            st.session_state.clear()
            st.rerun()
        return api


def workspace_selector(api: PracticeDeskApi) -> dict | None:
    with st.sidebar:
        st.header("Workspace")
        try:
            workspaces = api.workspaces()
        except Exception as exc:
            show_error(exc)
            return None
        if not workspaces:
            st.info("No workspaces assigned yet.")
            return None
        labels = {f"{w['firm_name']} / {w['name']}": w for w in workspaces}
        current = st.session_state.get("active_workspace_id")
        index = next(
            (i for i, w in enumerate(workspaces) if w["id"] == current),
            0,
        )
        chosen_label = st.selectbox(
            "Active client workspace",
            list(labels),
            index=index,
            on_change=clear_chat_context,
            key="workspace_select",
        )
        workspace = labels[chosen_label]
        if workspace["id"] != current:
            st.session_state.active_workspace_id = workspace["id"]
            clear_chat_context()
        st.caption(f"Index version: {workspace['index_version']}")
        return workspace


def can_manage_firm(me: dict) -> bool:
    return any(f.get("role") in {"owner", "admin"} for f in me.get("firms", []))


def create_workspace_and_open(api: PracticeDeskApi, firm_id: int, name: str) -> None:
    created = api.create_workspace(firm_id, name)
    st.session_state.active_workspace_id = created["id"]
    st.session_state.pop("workspace_select", None)
    clear_chat_context()
    st.success(f"Workspace '{created['name']}' created. Opening it now…")
    st.rerun()


def page_onboarding(api: PracticeDeskApi, me: dict) -> None:
    st.header("Welcome to Practice Desk")
    if not me.get("firms"):
        st.info(
            "Your account is not attached to an accounting firm yet. "
            "Ask your firm administrator to add you to their firm and workspace."
        )
        return
    if not can_manage_firm(me):
        st.info(
            "Your firm is ready, but no client workspace has been assigned to you yet. "
            "Please contact your firm administrator to get access."
        )
        return
    st.write(
        "Your accounting firm is ready. Create your first client workspace to start "
        "uploading documents and asking questions."
    )
    manageable = {f["firm_name"]: f["firm_id"] for f in me["firms"] if f.get("role") in {"owner", "admin"}}
    with st.form("onboarding_workspace"):
        firm_name = st.selectbox("Firm", list(manageable)) if len(manageable) > 1 else next(iter(manageable))
        client_name = st.text_input("Client or company name", placeholder="e.g. Juniper Transit")
        workspace_name = st.text_input("Workspace name (optional)", placeholder="Defaults to the client name")
        if st.form_submit_button("Create Workspace", type="primary"):
            name = (workspace_name or client_name).strip()
            if not name:
                st.warning("Enter a client or workspace name first.")
            else:
                try:
                    create_workspace_and_open(api, manageable[firm_name], name)
                except Exception as exc:
                    show_error(exc)


def page_dashboard(api: PracticeDeskApi, workspace: dict) -> None:
    st.header(f"Dashboard — {workspace['name']}")
    try:
        documents = api.documents(workspace["id"])
    except Exception as exc:
        show_error(exc)
        return
    counts = {
        "Total documents": len(documents),
        "Ready": sum(d["status"] == "ready" for d in documents),
        "Queued / Processing": sum(d["status"] in {"queued", "processing"} for d in documents),
        "Failed": sum(d["status"] == "failed" for d in documents),
    }
    columns = st.columns(4)
    for column, (label, value) in zip(columns, counts.items()):
        column.metric(label, value)
    st.subheader("Recent uploads")
    if documents:
        st.dataframe(
            [
                {
                    "Document": d["filename"],
                    "Status": d["status"].title(),
                    "Stage": d["stage"] or "-",
                    "Uploaded": d["created_at"],
                }
                for d in documents[:10]
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No documents uploaded yet. Use Upload Documents to get started.")


def page_upload(api: PracticeDeskApi, workspace: dict) -> None:
    st.header("Upload Documents")
    st.caption("PDF, PNG and JPEG are supported. Files are validated on the server and processed in the background.")
    files = st.file_uploader(
        "Choose one or more files",
        type=["pdf", "png", "jpg", "jpeg"],
        accept_multiple_files=True,
    )
    simulate = st.checkbox(
        "Demo only: simulate a transient failure (firm admins only)",
        value=False,
        help="The first processing attempt fails so you can demonstrate a safe retry.",
    )
    if st.button("Upload", type="primary", disabled=not files):
        try:
            result = api.upload(
                workspace["id"],
                [(f.name, f.getbuffer()) for f in files],
                simulate=simulate,
            )
            st.success(f"Accepted {len(result['documents'])} file(s). Processing continues in the background.")
            for document in result["documents"]:
                st.write(
                    f"- `{document['id']}` — {document['filename']} — "
                    f"{'duplicate, reused existing record' if document['duplicate'] else document['status']}"
                )
        except Exception as exc:
            show_error(exc)


def page_documents(api: PracticeDeskApi, workspace: dict) -> None:
    if st_autorefresh:
        st_autorefresh(interval=5000, key="document_status_refresh")
    st.header("Documents")
    st.caption("Status refreshes automatically every five seconds.")
    try:
        documents = api.documents(workspace["id"])
        if st.button("Refresh now"):
            st.rerun()
        if not documents:
            st.info("No documents yet.")
            return
        options = {f"{d['filename']} ({d['status']})": d for d in documents}
        selected_label = st.selectbox("Select a document", list(options))
        document = options[selected_label]
        st.write(
            f"**ID:** `{document['id']}`  |  **Status:** {document['status'].title()}  |  "
            f"**Stage:** {document['stage'] or '-'}"
        )
        if document["error"]:
            st.warning(f"Processing error: {document['error']}")
        col1, col2, col3 = st.columns(3)
        if col1.button("Inspect extraction"):
            st.session_state.inspect_document = document["id"]
        if col2.button("Retry", disabled=document["status"] != "failed"):
            try:
                api.retry(document["id"])
                st.success("Job queued for retry.")
                st.rerun()
            except Exception as exc:
                show_error(exc)
        if col3.button("Download original"):
            try:
                st.download_button(
                    "Save file",
                    api.file_bytes(document["id"]),
                    file_name=document["filename"],
                )
            except Exception as exc:
                show_error(exc)
        if st.session_state.get("inspect_document") == document["id"]:
            st.divider()
            show_extraction(api, document["id"])
    except Exception as exc:
        show_error(exc)


def show_extraction(api: PracticeDeskApi, document_id: str) -> None:
    st.subheader("Extraction viewer")
    try:
        extraction = api.extraction(document_id)
    except Exception as exc:
        show_error(exc)
        return
    pages = extraction["pages"]
    if pages:
        page_numbers = [p["page_number"] for p in pages]
        page_number = st.selectbox("Page", page_numbers)
        tab_preview, tab_text, tab_fields, tab_rows, tab_flags = st.tabs(
            ["Original preview", "Transcription", "Invoice fields", "Line items", "Warnings / flags"]
        )
        with tab_preview:
            try:
                image = api.preview_bytes(document_id, page_number)
                st.image(image, use_container_width=True, caption=f"Page {page_number}")
            except Exception as exc:
                show_error(exc)
        with tab_text:
            page = next(p for p in pages if p["page_number"] == page_number)
            st.text_area("Page transcription", page["text"], height=260)
            st.caption(f"Extraction source: {page['source']}")
        with tab_fields:
            st.dataframe(extraction["invoice_fields"], use_container_width=True, hide_index=True)
        with tab_rows:
            st.dataframe(extraction["line_items"], use_container_width=True, hide_index=True)
            displayed = next((f for f in extraction["invoice_fields"] if f["field_name"] == "displayed_total"), None)
            if displayed:
                st.metric("Reported total", displayed["field_value"])
        with tab_flags:
            for item in extraction["warnings"]:
                st.warning(f"{item['type']}: {item['message']}")
            for item in extraction["flags"]:
                st.info(f"Page {item['page_number']} — {item['type']}: {item['message']}")
        try:
            st.download_button(
                "Export JSON",
                json.dumps(api.export_json(document_id), indent=2),
                file_name=f"{document_id}_extraction.json",
                mime="application/json",
            )
        except Exception as exc:
            show_error(exc)
    else:
        st.info("Extraction output will appear when processing finishes.")


def page_chat(api: PracticeDeskApi, workspace: dict) -> None:
    st.header(f"Chat — {workspace['name']}")
    try:
        documents = [d for d in api.documents(workspace["id"]) if d["status"] == "ready"]
    except Exception as exc:
        show_error(exc)
        return
    options = {"All ready documents": None}
    options.update({d["filename"]: d["id"] for d in documents})
    selected_label = st.selectbox(
        "Ask about",
        list(options),
        key="selected_chat_document",
        on_change=clear_chat_context,
    )
    document_id = options[selected_label]
    questions = SUGGESTED_QUESTIONS.get(workspace["name"], [])
    if questions:
        st.caption("Suggested: " + " | ".join(questions[:2]))
    question = st.text_input("Question", key="chat_question")
    if st.button("Ask", type="primary") and question.strip():
        try:
            st.session_state.chat_result = api.ask(workspace["id"], question.strip(), document_id)
        except Exception as exc:
            show_error(exc)
    result = st.session_state.get("chat_result")
    if result:
        st.subheader("Answer")
        st.write(result["answer"])
        st.caption(
            f"Retrieval: {result['cache_status']} — {result['elapsed_ms']} ms — "
            + f"{len(result['evidence'])} evidence passage(s)"
        )
        if result.get("conflicting"):
            st.warning("Conflicting or overriding deadlines found; both passages are shown.")
        for index, item in enumerate(result["evidence"], 1):
            with st.expander(f"{index}. {item['document_name']} — page {item['page_number']} — {item['section']}"):
                st.write("**Supporting passage**")
                st.write(item["passage"])
                st.write("**Surrounding context**")
                st.write(item["context"])
                try:
                    st.image(
                        api.preview_bytes(item["document_id"], item["page_number"]),
                        use_container_width=True,
                        caption=f"Original page {item['page_number']}",
                    )
                except Exception as exc:
                    st.caption(f"Preview unavailable: {exc}")
    st.divider()
    st.subheader("Recent history (this session account)")
    try:
        for item in api.history(workspace["id"])[:5]:
            st.write(f"**Q:** {item['question']}  \n**A:** {item['answer'][:180]}")
    except Exception as exc:
        show_error(exc)


def page_workspace_management(api: PracticeDeskApi, workspace: dict | None = None) -> None:
    st.header("Workspace Management")
    try:
        firms = api.firms()
    except Exception as exc:
        show_error(exc)
        return
    if not firms:
        st.info("No firms available. Register a firm first.")
        return
    firm_labels = {f["name"]: f["id"] for f in firms}
    default = 0
    if workspace:
        default = next((i for i, n in enumerate(firm_labels) if firm_labels[n] == workspace["firm_id"]), 0)
    firm_name = st.selectbox("Firm", list(firm_labels), index=default, key="manage_firm")
    firm_id = firm_labels[firm_name]

    with st.form("create_workspace"):
        name = st.text_input("New client workspace name", placeholder="e.g. Juniper Transit")
        if st.form_submit_button("Create workspace"):
            if not name.strip():
                st.warning("Enter a workspace name.")
            else:
                try:
                    create_workspace_and_open(api, firm_id, name.strip())
                except Exception as exc:
                    show_error(exc)

    try:
        firm_workspaces = [w for w in api.workspaces() if w["firm_id"] == firm_id]
    except Exception as exc:
        show_error(exc)
        return
    if not firm_workspaces:
        st.info("This firm has no client workspaces yet. Create the first one above.")
        return

    st.subheader("Workspaces in this firm")
    st.dataframe(
        [{"Name": w["name"], "ID": w["id"], "Index version": w["index_version"]} for w in firm_workspaces],
        use_container_width=True,
        hide_index=True,
    )
    chosen = st.selectbox(
        "Workspace to manage",
        {f"{w['name']} (#{w['id']})": w for w in firm_workspaces},
        key="manage_ws",
    )
    target = {f"{w['name']} (#{w['id']})": w for w in firm_workspaces}[chosen]
    if st.button("Open this workspace"):
        st.session_state.active_workspace_id = target["id"]
        st.session_state.pop("workspace_select", None)
        clear_chat_context()
        st.rerun()

    st.subheader("Members")
    try:
        members = api.workspace_users(target["id"])
    except Exception as exc:
        show_error(exc)
        members = []
    if members:
        st.dataframe(
            [{"Name": m["full_name"], "Email": m["email"], "Firm role": m["firm_role"],
              "Workspace role": m["role_in_workspace"]} for m in members],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("No users are assigned to this workspace yet.")
    with st.form("add_member"):
        st.caption("The user must already have an account. Assign them to this workspace and firm.")
        email = st.text_input("Registered user email")
        role = st.selectbox("Role", ["accountant", "client", "admin"])
        if st.form_submit_button("Add / update member"):
            try:
                api.add_member(firm_id, email.strip(), role, target["id"])
                st.success("Membership updated.")
                st.rerun()
            except Exception as exc:
                show_error(exc)


def page_demo_guide(workspace: dict | None) -> None:
    st.header("Demo Guide")
    st.markdown(
        """
        1. Upload a selectable-text invoice, then a scanned invoice, from **Upload Documents**.
        2. Open **Documents** and inspect structured rows, the reported total and review flags.
        3. Ask the long agreement a deadline question in **Chat**, then open the cited page preview.
        4. Ask a question unrelated to the workspace to see the honest no-answer response.
        5. Upload the same bytes again to see deduplication; upload the damaged PDF to see failure isolation.
        6. Repeat a question to see a cache hit, then upload a new document to see invalidation.
        7. Switch workspaces and accounts to check firm and client isolation.
        """
    )
    st.subheader("Suggested questions for this workspace")
    suggestions = SUGGESTED_QUESTIONS.get(workspace["name"], []) if workspace else []
    for question in suggestions or ["Ask about any uploaded document."]:
        st.write(f"- {question}")


def main() -> None:
    api = auth_sidebar()
    if api is None:
        st.info("Sign in or create an account to continue.")
        st.stop()
    me = st.session_state.get("me", {})
    workspace = workspace_selector(api)

    if workspace is None:
        page = st.sidebar.radio(
            "Navigation", ["Get Started", "Workspace Management", "Demo Guide"], key="nav_no_workspace"
        )
        with st.sidebar:
            st.divider()
            st.caption("Backend: " + os.getenv("BACKEND_URL", "configured in secrets"))
        if page == "Get Started":
            page_onboarding(api, me)
        elif page == "Workspace Management":
            page_workspace_management(api, None)
        else:
            page_demo_guide(None)
        return

    page = st.sidebar.radio("Navigation", PAGES, key="nav")
    with st.sidebar:
        st.divider()
        st.caption("Backend: " + os.getenv("BACKEND_URL", "configured in secrets"))
    if page == "Dashboard":
        page_dashboard(api, workspace)
    elif page == "Upload Documents":
        page_upload(api, workspace)
    elif page == "Documents":
        page_documents(api, workspace)
    elif page == "Chat":
        page_chat(api, workspace)
    elif page == "Workspace Management":
        page_workspace_management(api, workspace)
    else:
        page_demo_guide(workspace)


if __name__ == "__main__":
    main()
