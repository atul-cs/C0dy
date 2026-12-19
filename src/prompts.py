from functools import lru_cache
@lru_cache
def load_prompt(prompt_name:str):
    with open(f'src/prompts/{prompt_name}.md','r',encoding='utf-8') as f:
        return f.read()