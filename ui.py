import streamlit as st
import os
import httpx

API_URL = os.getenv('API_URL','http://localhost:8000')

st.set_page_config(page_title="Doubt Solver", layout="wide")
if "messages" not in st.session_state:
    st.session_state.messages = []

st.title("Doubt Solver!")
st.write("Send your queries below to get response along with source/page number.")

st.sidebar.header('Settings')
model = st.sidebar.selectbox("Models:", ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash","gemini-3.6-flash","gemini-4-hydrogen"])
reasoning_effort = st.sidebar.selectbox("Reasoning:", ["minimal","low", "medium", "high"])
# history = st.sidebar.toggle("History")

for msg in st.session_state.messages:
    with st.chat_message(msg['role']):
        st.markdown(msg['content'])
        if msg.get('citations'):
            with st.expander("Sources"):
                for source,page in msg['citations']:
                    st.write(f'- **{source.split('/')[-1]}** (page{page})')


if prompt := st.chat_input("Ask any question from your notes"):
    st.session_state.messages.append({'role':'user','content':prompt})
    with st.chat_message('user'):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner('Searching notes and generating answer...'):
            try:
                response = httpx.post(
                    f'{API_URL}/ask',
                    json={'prompt':prompt,'model':model,'reasoning_effort':reasoning_effort},
                    timeout=60
                )
                response.raise_for_status()
                data = response.json()

                answer = data['answer']
                citations = list(
                    dict.fromkeys((c['source'],c['page_number']) for c in data.get('citations',[]))
                )
                if data.get('is_answered'):
                    st.markdown(answer)
                    if citations:
                        with st.expander('Sources'):
                            for source,page in citations:
                                st.write(f'- **{source.split('/')[-1]}** (page-{page})')
                else:
                    st.warning(answer)
                    citations=[]
                
                st.session_state.messages.append({'role':'assistant','content':answer,'citations':citations})

            except httpx.RequestError:
                st.error('Could not reach the backend API.')

            except httpx.HTTPStatusError as e:
                st.error(f'Http error: {e}')