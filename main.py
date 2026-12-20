# Built-in
from fastapi.responses import FileResponse
from contextlib import asynccontextmanager
import logging
# External / Installed
from fastapi import FastAPI, HTTPException
# Internal files
from src.schemas import InputText, GeminiFormat, ask, ask_alexa, close_clients

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        # logging.FileHandler("src/log/main.log",mode='w', encoding="utf-8"), # Uncomment to store data.
        logging.StreamHandler()
    ],
    force=True
)
for i in ['httpcore','httpx','httpx2','openai']: logging.getLogger(i).setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_clients()

app = FastAPI(lifespan=lifespan)

# Root - Get
@app.get('/')
async def root():
    # return {"message": "Welcome to root of the Page."}
    return FileResponse('index.html')

# Ask - POST
@app.post('/ask')
async def message_to_gemini(input: InputText) -> GeminiFormat:
    try: 
        return (await ask(input)).response
    except Exception as e:
        logger.exception(e)
        raise HTTPException(status_code=502,detail="Facing some problem. Please try later.")

@app.post('/alexa') # Worthy - Will do later.
async def reply(input:dict):
    prompt = input.get('request',{}).get('intent',{}).get('slots',{}).get('query',{}).get('value','Hello there.')
    logger.info(f'Response from alexa: {input}')
    response = await ask_alexa(str(prompt))
    logger.info(f'Response from gemini: {response}')
    return {
        "version": "1.0",
        "response": {
            "outputSpeech": {
                "type": "PlainText",
                "text": response
            },
            "reprompt": {
                "outputSpeech": {
                    "type": "PlainText",
                    "text": "Please resend the prompt!"
                }
            },
            "shouldEndSession": False
        }
    }