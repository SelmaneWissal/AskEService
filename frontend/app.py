import os

import requests
import streamlit as st

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
REQUEST_TIMEOUT_SECONDS = 60

st.set_page_config(page_title="AskEService", layout="centered")

st.title("AskEService")
st.caption(
    "Assistant informatif pour les démarches en ligne. "
    "Les réponses n'ont pas de valeur officielle : consultez toujours la source."
)

with st.sidebar:
    st.header("Paramètres")
    backend_url = st.text_input("URL du backend", value=BACKEND_URL)
    top_k = st.slider("Nombre d'extraits pertinents (top-k)", min_value=1, max_value=10, value=4)
    st.divider()
    st.subheader("À propos")
    st.write(
        "AskEService répond aux questions à partir des pages collectées "
        "automatiquement et cite les sources utilisées."
    )
    st.warning(
        "Ne saisissez aucune donnée personnelle. L'assistant ne remplace pas "
        "les informations officielles de l'administration."
    )

if "messages" not in st.session_state:
    st.session_state.messages = []


def render_sources(sources: list[dict]) -> None:
    if not sources:
        return
    st.markdown("**Sources :**")
    for source in sources:
        label = source.get("title") or source.get("url")
        st.markdown(f"- [{label}]({source.get('url')})")


for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        render_sources(message.get("sources", []))

question = st.chat_input("Posez votre question sur une démarche...")

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"), st.spinner("Recherche dans les sources..."):
        try:
            response = requests.post(
                f"{backend_url.rstrip('/')}/api/v1/ask",
                json={"question": question, "top_k": top_k},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
        except requests.RequestException as exc:
            st.error(f"Backend injoignable : {exc}")
        else:
            if response.status_code != 200:
                try:
                    detail = response.json().get("detail", response.text)
                except ValueError:
                    detail = response.text
                st.error(f"Erreur du backend ({response.status_code}) : {detail}")
            else:
                payload = response.json()
                answer = payload.get("answer", "")
                sources = payload.get("sources", [])
                st.markdown(answer)
                render_sources(sources)
                if not payload.get("found", True):
                    st.info("Aucun passage pertinent n'a été trouvé dans l'index.")
                st.session_state.messages.append(
                    {"role": "assistant", "content": answer, "sources": sources}
                )
