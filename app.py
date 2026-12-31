import streamlit as st

st.title("Source Checker")
st.write("Paste a public source's URL to check whether it can be collected reliably")
url = st.text_input("URL: ")

if url != "":
    st.write(f"Checking: {url}")

    