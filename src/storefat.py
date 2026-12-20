# Built-in
import os
import asyncio
import logging
import re
import uuid
from time import perf_counter
# External / Installed
from qdrant_client import AsyncQdrantClient, models
from openai import AsyncOpenAI, RateLimitError
from dotenv import load_dotenv
# Internal files
from src.models import Chunk

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s - %(message)s",
)

try:
    import pymupdf
except ModuleNotFoundError:
    logging.info("Installing pymupdf")
    import subprocess
    import shutil
    import sys
    if shutil.which('uv'):
        subprocess.check_call(['uv','pip','install','pymupdf'])
    else:
        subprocess.check_call([sys.executable,'-m','pip','install','pymupdf'])
    import pymupdf


load_dotenv()
gemini = AsyncOpenAI(base_url='https://generativelanguage.googleapis.com/v1beta/openai/',api_key= os.getenv('GEMINI_API_KEY'))
qdrantClient = AsyncQdrantClient(
    url=os.getenv('QDRANT_URL', "http://localhost:6333"),
    api_key=os.getenv('QDRANT_API_KEY') or None,
)

for i in ['httpcore','httpx','httpx2','openai']: logging.getLogger(i).setLevel(logging.WARNING)

# Single chunk creater.
def create_chunks(text: str, source: str, page_number:int, chunk_size: int, overlap: int, counter: int) -> list[Chunk]:
    chunks_list = []
    i = 0
    end = len(text)
    while (i<end):
        if i+chunk_size<end:
            t = text[i:i+chunk_size]
        else:
            t = text[i:end]
            i=end
        i+=chunk_size-overlap
        if len(t)<35 or not t: continue # Ignoring too small chunks.
        chunk = Chunk(text=t,source=source,page_number=page_number,chunk_index=counter)
        counter+=1
        chunks_list.append(chunk)
    return chunks_list

# Removes unknown characters, extra spaces and new lines.
def clean_text(text: str) -> str:
    text = re.sub(r"[\ue000-\uf8ff]", "", text) 
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()

# Creating multiple chunks while reading data from PDFs.
def chunker(source: str, chunk_size: int = 800, overlap: int = 150) -> list[Chunk]:
    all_chunks = []
    with pymupdf.open(source) as doc:
        counter = 0
        for i,j in enumerate(doc,start=1):
            t = j.get_text("text",flags=pymupdf.TEXT_DEHYPHENATE,sort=True)
            t = clean_text(t)
            chunks = create_chunks(t,source,i,chunk_size,overlap,counter)
            counter+=len(chunks)
            all_chunks.extend(chunks)
    return all_chunks

# Creates Collection if not exisiting. (Usually used once)
async def create_collection(collection_name: str ,vector_size: int = 3072,client:AsyncQdrantClient=qdrantClient) -> None:
    if not await client.collection_exists(collection_name=collection_name):
        await client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=vector_size,
                distance=models.Distance.COSINE
            )
        )
        logging.info(f"Created collection: '{collection_name}'")
    else:
        logging.info(f'\'{collection_name}\' collection exists.')

async def embedding_using_gemini(input: list[str] | str):
    response = await gemini.embeddings.create(input=input,model='gemini-embedding-2')
    return ([i.embedding for i in response.data],response.usage)

# Batch Embedding all chunks.
async def embed(all_chunks:list[Chunk], batch_size: int = 25):
    i=0
    end=len(all_chunks)
    vectors = []
    retry_counter = 0
    while i<end:
        if i+batch_size>end:
            batch_chunks = all_chunks[i:end]
        else:
            batch_chunks = all_chunks[i:i+batch_size]

        batch_text = [j.text for j in batch_chunks]
        try: 
            response,usage = await embedding_using_gemini(batch_text)
            vectors.extend(response)

            # logging.info(f'Free Model' if usage is None else usage)
            i += batch_size
            if len(all_chunks)-i>100:
                logging.info(f"Chunks left: {len(all_chunks)-i}")
            retry_counter = 0
        except RateLimitError:
            retry_counter +=1
            logging.warning('-------------------------RateLimitError-Waiting-60 sec!-------------------------\n')
            await asyncio.sleep(60)
            if retry_counter>4:
                logging.critical('Tried 5 times, please use a differnt model for embedding.')
                raise RuntimeError

    return vectors

# Create Points Struct
def create_pointstruct(all_chunks: list[Chunk], all_vectors: list[list[float]]):
    all_points = []
    for chunk,vector in zip(all_chunks,all_vectors,strict=True):
        raw_id = str(uuid.uuid5(uuid.NAMESPACE_DNS,f"{chunk.source}:{chunk.page_number}:{chunk.chunk_index}"))
        point = models.PointStruct(
            id = raw_id,
            vector = vector,
            payload = chunk.model_dump(),
        )
        all_points.append(point)
    return all_points

# Upserting points to Qdrant Client.
async def upload(collection_name: str, points: list[models.PointStruct],client:AsyncQdrantClient = qdrantClient) -> bool:
    result = await client.upsert(collection_name,points)
    if result.status == 'completed':
        return True
    else:
        return False

async def ingest(sources: list[str],batch_size:int = 50, collection_name: str = 'KnowledgeBase') -> None:
    try:
        await create_collection(collection_name)
        tt = perf_counter()

        for i in range(len(sources)):
            tstart = perf_counter()
            chunks = chunker(sources[i])
            t1 = perf_counter()
            logging.info(f"Chunks Created from '{sources[i]}', has {len(chunks)} chunks. ({t1-tstart:.5f})")

            vecs = await embed(chunks,batch_size)
            t2 = perf_counter()
            logging.info(f'Embeddings created. ({t2-t1:.5f})')

            points = create_pointstruct(chunks,vecs)
            await upload(collection_name,points)
            t1 = perf_counter()
            logging.info(f'Uploaded to database. ({t1-t2:.5f})')

            logging.info(f'-----------Completed: {i+1} (sources), Left: {len(sources)-i-1} -----------')

        logging.info(f'Completion time: {perf_counter()-tt:.5f}sec')
    except Exception as e:
        logging.exception(e)
    finally:
        await qdrantClient.close()
        await gemini.close()

if __name__=='__main__':
    asyncio.run(ingest(input('Enter sources (separated by spaces): ').split(),collection_name='KnowledgeBase800'))