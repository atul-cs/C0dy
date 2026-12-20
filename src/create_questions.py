import logging
import asyncio
import json
from pathlib import Path

from qdrant_client import AsyncQdrantClient,models
from dotenv import load_dotenv

from src.schemas import chat_parse,close_clients, qdrantClient
from src.models import question_format
from src.prompts import load_prompt
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s - %(message)s",
    force=True
)
for i in ['httpcore','httpx','httpx2','openai']: logging.getLogger(i).setLevel(logging.WARNING)

factoid_prompt = load_prompt('factoid')
multi_hop_prompt = load_prompt('multi-hop')
unanswer_prompt = load_prompt('unanswer')

async def findChunkSize(sources: list[str],collection_name:str='KnowledgeBase800',client:AsyncQdrantClient = qdrantClient) -> list[int]:
    chunk_sizes = []
    for i in sources:
        a = await client.count(
        collection_name=collection_name,
        count_filter=models.Filter(
            must=[
                models.FieldCondition(
                    key='source',
                    match=models.MatchValue(value=i)
                    )
                ]
            ),
        exact=True
        )
        chunk_sizes.append(a.count)
    return chunk_sizes

def divide_questions(path,sizes: list[int],total_questions: int,min):
    total = sum(sizes)
    total_questions-= min*len(sizes)
    return {j:int(min+(i/total)*total_questions) for i,j in zip(sizes,path)}

async def get_chunks(source: str,chunk_index:int,limit: int=1):
    if limit!=1:
        m = models.MatchAny(any=[chunk_index, chunk_index + 1,chunk_index + 2])
        l = 3
    else:
        m = models.MatchValue(value=chunk_index)
        l = 1
    points = await qdrantClient.scroll(
        collection_name="KnowledgeBase800",
        scroll_filter=models.Filter(
            must=[
                models.FieldCondition(
                    key="source",
                    match=models.MatchValue(value=source),
                    ),
                models.FieldCondition(
                    key="chunk_index",
                    match=m,
                    ),
                ]
            ),
        limit=l,
        with_payload=True,
        with_vectors=False,
        )
    return points[0]

async def create_questions(Max_Questions: int, Min_questions: int, sources: str,destination: str = 'src/testdataset.json'):
    try: 
        file_paths = [f'./{i.as_posix()}' for i in Path(sources).rglob('NLP*')]
        chunk_size = await findChunkSize(file_paths)
        total = sum(chunk_size)
        Max_Questions-= Min_questions*len(chunk_size)
        l = {i:(int(Min_questions+(j/total)*Max_Questions),j) for i,j in zip(file_paths,chunk_size)}
        all_questions = []
        for source,tup in l.items():
            counter =0
            logging.info(f'Source: {source} with total chunks: {tup[1]} will make questions {tup[0]}')
            for i in range(2,tup[1],int(tup[1]/tup[0])):
                if counter<tup[0]/2:
                    c = (await get_chunks(source,i))[0].payload
                    prompt = factoid_prompt.format(chunks= c)
                elif counter<tup[0]*3/4:
                    c = await get_chunks(source,i,3)
                    prompt = multi_hop_prompt.format(chunks= str([i.payload for i in c]))
                else:
                    c = (await get_chunks(source,i))[0].payload
                    prompt = unanswer_prompt.format(chunks= c)
                counter+=1

                response,_ = await chat_parse(prompt,response_format=question_format)
                result = response.parsed or question_format.model_validate_json(response.content)
                all_questions.append(result.model_dump())

        with open(destination,'w',encoding='utf-8') as f:
            json.dump(all_questions,f,indent=4,ensure_ascii=False)
            logging.info(f'Written all question at \'{destination}\'')
    finally:
        await close_clients()

if __name__ == '__main__':
    asyncio.run(create_questions(Max_Questions=80,Min_questions=6,sources='src/pdfs/',destination='src/Testdata.json'))