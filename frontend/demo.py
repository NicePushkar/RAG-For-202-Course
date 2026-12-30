import os
import base64
import streamlit as st
import httpx

st.title("Northwind · Demo")
s = st.session_state


def call(path, data=None, method=None):
    r = httpx.request(
        method or ("POST" if data else "GET"),
        os.getenv("API", "http://localhost:8000") + "/api/v1/" + path,
        json=data,
        headers={"Authorization": "Bearer " + s["token"]} if "token" in s else {},
        timeout=320,
    )
    if not r.is_success:
        st.error(r.json()["detail"])
        st.stop()
    return r.json()


if "token" not in s:
    user = st.text_input("User ID")
    password = st.text_input("Password", type="password")
    if st.button("Sign in"):
        s.update(call("login", dict(user_id=user, password=password)))
        s.history = []
        st.rerun()
    st.stop()
st.caption(s.company + " · " + s.role)
if st.button("Sign out"):
    s.clear()
    st.rerun()
if s.role == "Department Admin":
    with st.expander("Manage documents"):
        docs = {
            x["doc_id"]: x["title"]
            for x in call("documents")
            if x["department"] == s.department
        }
        key = st.selectbox(
            "Document", ["New", *docs], format_func=lambda k: docs.get(k, k)
        )
        title = st.text_input("Title", docs.get(key, ""), key=key)
        level = st.selectbox("Access", ["Department", "All staff", "Managers only"])
        f = st.file_uploader("Choose file", type=["md", "html", "pdf", "docx"])
        if f and st.button("Save version"):
            st.write(
                call(
                    "documents" if key == "New" else "documents/" + key,
                    dict(
                        title=title,
                        access_level=level,
                        format=f.name.split(".")[-1].lower(),
                        content=base64.b64encode(f.getvalue()).decode(),
                    ),
                    "POST" if key == "New" else "PUT",
                )
            )
        if key != "New" and st.checkbox("Confirm deletion") and st.button("Delete"):
            call("documents/" + key, method="DELETE")
            st.rerun()
if s.role == "Auditor":
    st.json(call("metrics"))
    st.stop()
if q := st.chat_input("Ask a question"):
    s.history.append((q, call("chat", {"question": q})))
for i, (q, a) in enumerate(s.history):
    st.chat_message("user").text(q)
    with st.chat_message("assistant"):
        st.text(a["status"] + "\n" + a["answer"])
        rid = a["request_id"]
        if a["status"] == "Pending review":
            if st.button("Refresh", key=rid):
                s.history[i] = (q, call("answers/" + rid))
                st.rerun()
            continue
        for c in a["citations"]:
            st.text(f"{c['title']} · {c['section']} · v{c['version']}")
        with st.form(rid):
            rating = st.radio("Rating", ["Helpful", "Not helpful"], key="r" + rid)
            comment = st.text_input("Comment", key="c" + rid)
            if st.form_submit_button("Send"):
                call(
                    "feedback",
                    dict(request_id=rid, rating=rating == "Helpful", comment=comment),
                )
                st.success("Saved")
