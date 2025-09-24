import streamlit as st
import json
import yaml
import requests

st.set_page_config(layout="wide")


#  Sidebar Settings 


with st.sidebar:
    st.title("Settings")
    api_key = st.text_input("OpenRouter API Key", type="password")
    if not api_key:
        st.warning("Please enter your OpenRouter API key to proceed.")

    st.subheader("Structuring Model (OpenRouter)")
    model_or = st.selectbox("Select Model", [
        "x-ai/grok-4-fast:free",
        "nvidia/nemotron-nano-9b-v2:free",
        "meta-llama/llama-4-maverick:free",
        "meta-llama/llama-4-scout:free",
        "deepseek/deepseek-chat-v3.1:free",
        "moonshotai/kimi-k2:free",
        "mistralai/mistral-small-3.2-24b-instruct:free",
        "tngtech/deepseek-r1t-chimera:free",
        "openai/gpt-oss-120b:free",
        "qwen/qwen3-coder:free"
    ])

    ollama_model = "mistral:7b"
    st.info(f"Ollama Model: {ollama_model} (running on localhost:11434)")

    try:
        response = requests.get("http://localhost:11434/api/tags", timeout=5)
        if response.status_code == 200:
            models = response.json().get("models", [])
            if any(m["name"].startswith(ollama_model) for m in models):
                st.success("Ollama is running and model is available.")
            else:
                st.error(f"Model '{ollama_model}' not found. Run 'ollama pull {ollama_model}' in your terminal.")
        else:
            st.error(f"Ollama server returned status {response.status_code}. Ensure it's running.")
    except requests.RequestException as e:
        st.error(f"Ollama server not running on localhost:11434. Start it with 'ollama serve'. Error: {str(e)}")

#Main Application Interface 

st.title("Prompt Structurer & Analyzer")
st.markdown(
    "Enhance your prompts for better accuracy, reduced hallucinations, "
    "and token efficiency using OpenRouter for structuring and Ollama for responses."
)

user_prompt = st.text_area("Enter your natural language prompt:", height=150)
format_choice = st.multiselect("Output Formats", ["JSON", "YAML"], default=["JSON"])
compare_raw = st.checkbox("Compare with raw prompt (for token savings & quality rating)", value=False)
submit = st.button("Process and Generate Response")


#Function to Query OpenRouter for Structure


def query_openrouter_for_structure(prompt, model, format_type):
    if not api_key:
        return "Error: API key required.", {}

    meta_prompt = f"""
    Convert the following user prompt into a structured {format_type} format for better LLM accuracy and reduced hallucinations.
    Use this schema:
    - task: The main task from the prompt.
    - instructions: "Respond accurately without hallucinations. Use only provided info."
    - output_format: "{format_type}"
    - examples: [] (add any examples extracted from the prompt)
    User prompt: {prompt}
    Output ONLY the {format_type} string.
    """
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    data = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a prompt structurer."},
            {"role": "user", "content": meta_prompt}
        ],
        "response_format": {"type": "json_object"} if format_type == "JSON" and model.startswith(("x-ai", "openai")) else None
    }

    try:
        response = requests.post(url, headers=headers, json=data, timeout=30)
        response.raise_for_status()
        result = response.json()
        structured = result["choices"][0]["message"]["content"]
        if format_type == "YAML":
            try:
                structured_dict = yaml.safe_load(structured)
                structured = yaml.dump(structured_dict, sort_keys=False)
            except yaml.YAMLError as e:
                if format_type == "JSON":
                    try:
                        structured_dict = json.loads(structured)
                        structured = yaml.dump(structured_dict, sort_keys=False)
                    except json.JSONDecodeError:
                        return f"Error parsing structured output: {str(e)}", {}
        return structured, result.get("usage", {})
    except Exception as e:
        return f"Error: {str(e)}", {}



#Function to Query Ollama 



def query_ollama(prompt, model, stream=False):
    url = "http://localhost:11434/api/chat"
    data = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a helpful assistant. Follow the structured prompt exactly."},
            {"role": "user", "content": prompt}
        ],
        "stream": stream
    }
    if stream:
        try:
            response = requests.post(url, json=data, stream=True, timeout=30)
            response.raise_for_status()
            def generate():
                full_response = ""
                for line in response.iter_lines():
                    if line:
                        chunk = json.loads(line)
                        content = chunk.get("message", {}).get("content", "")
                        full_response += content
                        yield content
                return full_response
            return generate()
        except requests.ConnectionError:
            return "Error: Connection refused. Ensure Ollama is running on localhost:11434 with 'ollama serve'."
        except requests.RequestException as e:
            return f"Error connecting to Ollama: {str(e)}. If 404, model '{model}' may not be pulled – run 'ollama pull {model}'."
    else:
        try:
            response = requests.post(url, json=data, timeout=30)
            response.raise_for_status()
            result = response.json()
            return result["message"]["content"], {}
        except Exception as e:
            return f"Error: {str(e)}", {}



# Function to Query OpenRouter for Rating



def query_openrouter_for_rating(structured_response, raw_response, model):
    if not api_key:
        return "Error: API key required."

    rating_prompt = f"""
    Evaluate the following two responses to the user prompt: '{user_prompt}'.
    
    Structured Response: {structured_response}
    
    Raw Response: {raw_response}
    
    Rate each response out of 10 based on accuracy, relevance, lack of hallucinations, and overall quality.
    Provide a score (1-10) and a brief explanation why for each.
    
    Output in JSON format:
    {{
        "structured_score": <number>,
        "structured_why": "<explanation>",
        "raw_score": <number>,
        "raw_why": "<explanation>"
    }}
    """

    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    data = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are an impartial evaluator."},
            {"role": "user", "content": rating_prompt}
        ],
        "response_format": {"type": "json_object"}
    }
    try:
        response = requests.post(url, headers=headers, json=data, timeout=30)
        response.raise_for_status()
        result = response.json()
        rating_json = json.loads(result["choices"][0]["message"]["content"])
        return rating_json
    except Exception as e:
        return {"error": str(e)}
    

# Main Execution Block 



if submit and user_prompt and api_key:
    with st.spinner("Structuring prompt with OpenRouter..."):
        results = {}
        structured_responses = {}
        raw_response = None
        structured_prompts = {}
        structured_tokens = {}
        
        st.header("Structured Prompts")
        for fmt in format_choice:
            structured, or_usage = query_openrouter_for_structure(user_prompt, model_or, fmt)
            if "Error" in structured:
                st.error(structured)
                continue
            structured_prompts[fmt] = structured
            structured_tokens[fmt] = or_usage.get("total_tokens", "N/A")
            
            st.subheader(f"Structured Prompt ({fmt}):")
            st.code(structured, language=fmt.lower())
            st.info(f"Structuring tokens used: {structured_tokens[fmt]}")

        if structured_prompts:
            col1, col2 = st.columns([3, 2])
            
            with col1:
                st.header("Ollama Structured Responses")
                for fmt, structured in structured_prompts.items():
                    response_gen = query_ollama(structured, ollama_model, stream=True)
                    if isinstance(response_gen, str) and "Error" in response_gen:
                        st.error(response_gen)
                        continue
                    
                    with st.expander(f"Structured Response ({fmt}):", expanded=True):
                        response_placeholder = st.empty()
                        full_response = ""
                        for chunk in response_gen:
                            full_response += chunk
                            response_placeholder.markdown(full_response)
                    structured_responses[fmt] = full_response
                    results[fmt] = {"structured": structured, "response": full_response, "tokens": structured_tokens[fmt]}

            if compare_raw:
                with col2:
                    st.header("Ollama Raw Response")
                    raw_gen = query_ollama(user_prompt, ollama_model, stream=True)
                    if isinstance(raw_gen, str) and "Error" in raw_gen:
                        st.error(raw_gen)
                    else:
                        with st.expander("Raw Response:", expanded=True):
                            response_placeholder = st.empty()
                            full_response = ""
                            for chunk in raw_gen:
                                full_response += chunk
                                response_placeholder.markdown(full_response)
                            raw_response = full_response
                    st.info("Tokens used (raw structuring): N/A (direct to Ollama)")

                    if structured_responses and raw_response:
                        first_structured = list(structured_responses.values())[0]
                        ratings = query_openrouter_for_rating(first_structured, raw_response, model_or)
                        if "error" in ratings:
                            st.error(ratings["error"])
                        else:
                            with st.container():
                                st.subheader("OpenRouter Ratings (out of 10)")
                                st.write(f"Structured Score: {ratings['structured_score']} - Why: {ratings['structured_why']}")
                                st.write(f"Raw Score: {ratings['raw_score']} - Why: {ratings['raw_why']}")