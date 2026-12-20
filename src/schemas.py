# Built-in
import os
import json
import logging
import asyncio
from time import perf_counter
# External / Installed
from qdrant_client import AsyncQdrantClient
from openai import AsyncOpenAI, RateLimitError, InternalServerError
from dotenv import load_dotenv
# Internal files
from src.models import InputText, GeminiFormat, ResponseWithUsage, ModelError, Chunk, QdrantClientError
from src.prompts import load_prompt

load_dotenv()
logger = logging.getLogger(__name__)
gemini = AsyncOpenAI(base_url='https://generativelanguage.googleapis.com/v1beta/openai/',api_key= os.getenv('GEMINI_API_KEY'))
openrouter = AsyncOpenAI(base_url='https://openrouter.ai/api/v1',api_key= os.getenv('OPENROUTER_API_KEY'))
# qdrantClient = AsyncQdrantClient(url=os.getenv('QDRANT_URL', "http://localhost:6333"))
qdrantClient = AsyncQdrantClient(path=os.getenv('QDRANT_PATH','src/qdrant_local'))

async def close_clients():
    results = await asyncio.gather(
        gemini.close(),
        openrouter.close(),
        qdrantClient.close(),
        return_exceptions=True,
    )
    results = [i for i in results if isinstance(i,Exception)]
    if results!=[]: logger.error(results)

async def chat_parse(
    prompt:str,
    systemprompt:str = "",
    model: str='gemini-3.5-flash-lite',
    reasoning_effort: str = 'minimal',
    response_format = GeminiFormat,
    retry_limit: int = 3,
    retry_time: int = 30,
    ):
    if systemprompt=="":
        message = [{'role':'user','content':prompt}]
    else:
        message = [{'role':'system','content':systemprompt},{'role':'user','content':prompt}]
    
    client = openrouter if '/' in model else gemini
    for _ in range(retry_limit):
        try:
            response = await client.chat.completions.parse(
                model=model,
                messages=message,
                reasoning_effort=reasoning_effort,
                response_format=response_format,
                )
            answer = response.choices[0].message
            return (answer,response.usage)
        except RateLimitError:
            logger.info(f'---------------RateLimitError Waiting {retry_time} secs.---------------')
            await asyncio.sleep(retry_time)
        except InternalServerError:
            logger.info(f'---------------InternalServerError (503) 3 secs.---------------')
            await asyncio.sleep(3)
        except UnboundLocalError:
            logger.info('---------------No response from google.apis---------------')
            raise ModelError('No response from google.apis')
    raise ModelError('No response from google.apis')

async def query(
    input: str,
    top_k: int=8,
    score_threshold: float=0.57,
    collection_name:str ='KnowledgeBase800', # Newer KnowledgeBase with chunk size 800/150
    retry_limit:int=2,
    ):
    for _ in range(retry_limit):
        try:
            response = await gemini.embeddings.create(model='gemini-embedding-2',input=input)
        except RateLimitError:
            logger.error("RateLimitError on Embedding Model...")
            await asyncio.sleep(3)
            continue
        try:
            result = await qdrantClient.query_points(
            collection_name=collection_name,
            query=response.data[0].embedding,
            limit=top_k,
            score_threshold=score_threshold,
            )
            return (result.points,response.usage)
        except Exception as e:
            logger.critical(e)
            raise QdrantClientError('Failed to connect to Qdrant. Make sure it\'s turned on.')

async def ask(input: InputText,retry_limit: int=2) -> ResponseWithUsage:
    resWithUsage = ResponseWithUsage()
    resWithUsage.model=input.model
    for _ in range(retry_limit):
        try:
            t1=perf_counter()
            results,_ = await query(input.prompt) # Embedding cost is so small hence ignored.
            resWithUsage.retrieval_ms = (perf_counter()-t1)*1000

            if results==[]:
                return resWithUsage
            retrived_chunks = [i.payload for i in results]
            resWithUsage.retrived_chunks_score = [(i.score,Chunk.model_validate(i.payload)) for i in results]

            resWithUsage.system_prompt = load_prompt('teacher').format(retrived_chunks=retrived_chunks)
            t1=perf_counter()
            response,usage = await chat_parse(
                input.prompt,
                resWithUsage.system_prompt,
                input.model,
                input.reasoning_effort,
                )
            resWithUsage.llm_ms = (perf_counter()-t1)
            
            r2 = response.parsed
            resWithUsage.response=r2
            if usage is not None:
                resWithUsage.completion_tokens = usage.completion_tokens
                resWithUsage.prompt_tokens = usage.prompt_tokens
            if r2 is None:
                r2 = response.content
                if r2 is not None:
                    raw_json = json.loads(r2)
                    resWithUsage.response= GeminiFormat.model_validate(raw_json)
                else:
                    raise ValueError
            elif not r2.is_answered:
                resWithUsage.response.answer = 'Ask a proper question related to the subject.'
            return resWithUsage
        except Exception as e:
            logger.critical(e)
    raise ModelError('ask() failed.')

async def ask_alexa(prompt: str):
    response,_ = await chat_parse(prompt,systemprompt='You are on a live call with a user. Answer to his questions / queries in short. Few words only',reasoning_effort='minimal')
    return response.parsed.answer