import logging
import json
import asyncio

from openai import RateLimitError
from pydantic import TypeAdapter

from src.schemas import ask, close_clients, chat_parse
from src.prompts import load_prompt
from src.models import InputText, judgeFormat, question_format

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.FileHandler("log/eval.log", encoding="utf-8"),
        logging.StreamHandler()
    ],
    force=True
)

for i in ['httpcore','httpx','httpx2','openai']: logging.getLogger(i).setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

MODEL_COSTS = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-3.8-flash": (1.50, 7.50),
    "gemini-3.6-flash": (1.50, 7.50),
    "gemini-3-flash": (0.50, 3.00),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemma-4-31B": (0.20, 0.40),
    "gemma-4-26B": (0.032, 0.117),
    "gemini-embedding-2": 0.20,
    "gpt-6.3-astra": (8,40),
}

def estimate_cost(model: str,prompt_tokens: int= 0,completion_tokens: int = 0):
    try:
        if prompt_tokens!=0 and model in MODEL_COSTS:
                input_cost,output_cost = MODEL_COSTS.get(model)
                return ((prompt_tokens/1000000)*input_cost,(completion_tokens/1000000)*output_cost) if completion_tokens!=0 else (prompt_tokens/1000000)*input_cost
        else:
            return (0,0)
    except Exception as e:
        print(e)
        return (0,0)

async def main():
    try:
        result = await ask(InputText(prompt=input('Enter: '),reasoning_effort='high'))
        costi,costo = estimate_cost(result.model,result.prompt_tokens,result.completion_tokens)
        print(f'Answer: {result.response.answer}\nInput cost: {costi:.4f}$ (₹{costi*95:.2f}), Output cost: {costo:.4f}$ (₹{costo*95:.2f})')
    finally:
        await close_clients()

async def judge(
    question: str,
    ground_truth_answer: str,
    retrieved_chunks: list,
    candidate_answer: str,
    model:str='gemini-4-hydrogen',
    reasoning_effort:str='high',
    retry_limit:int =3,
    retry_time:int=30
    ):
    prompt= f"<question>\n{question}\n</question>\n\n<ground_truth_answer>\n{ground_truth_answer}\n</ground_truth_answer>\n\n<retrieved_chunks>\n{retrieved_chunks}\n</retrieved_chunks>\n\n<candidate_answer>\n{candidate_answer}\n</candidate_answer>"
    for _ in range(retry_limit):
        try:
            response,_ = await chat_parse(
                prompt,
                load_prompt('judge'),
                model,reasoning_effort=reasoning_effort,
                response_format=judgeFormat
                )
            break
        except RateLimitError:
            await asyncio.sleep(retry_time)
            logger.info(f'---------------RateLimitError Waiting {retry_time} secs.---------------')
    return response.parsed

async def start_test():
    try:
        with open('src/QuestionDataset.json','r',encoding='utf-8') as f:
            questions = TypeAdapter(list[question_format]).validate_json(f.read())
        model='gemini-3.5-flash-lite'
        cost=[]
        llm_speed=[]
        retreive_speed=[]
        similiary_score_mean=[]
        similiary_score_max=[]
        faith_score=[]
        completeness_score=[]
        refusal_rate=[]
        judge_count=0
        for question,j in zip(questions,range(1,len(questions)+1)):
            if j%2==0: continue
            logger.info(question.model_dump_json())
            try:
                result = await ask(InputText(prompt=question.question,model=model))
            except Exception as e:
                logger.critical(e)
                continue
            logger.info(result.model_dump_json(exclude='system_prompt'))
            score=0
            correct_source=False
            correct_chunk=False
            correct_answered=False
            correct_citations=False
            # Did it used the correct source.
            if question.question_type != 'unanswerable':
                if question.source_document in [k.source for k in result.response.citations]:
                    score+=1
                    correct_source= True
                # Did it retrieve the correct source / chunk.
                for chunk_index in question.chunk_indices:
                    if chunk_index in [i[1].chunk_index for i in result.retrived_chunks_score]:
                        score+=1
                        correct_chunk=True
                        break
                # Does this answer question by himself or only using INFO.
                if result.response.is_answered:
                    score+=1
                    correct_answered = True
            elif not result.response.is_answered:
                score+=3
                refusal_rate.append(0)
            elif result.response.is_answered:
                refusal_rate.append(1)

            # speeeeed.
            llm_speed.append(round(result.llm_ms,2))
            retreive_speed.append(round(result.retrieval_ms,2))
            scores = [k[0] for k in result.retrived_chunks_score]
            if scores==[]:
                similiary_score_max.append(0)
                similiary_score_mean.append(0)
            else:
                similiary_score_max.append(round(max(scores),3))
                similiary_score_mean.append(round(sum(scores)/len(scores),3))
            c1,c2=estimate_cost(model,result.prompt_tokens,result.completion_tokens)
            cost.append(c1+c2)
            logger.info(f'{j}. Score: {score}, Sources correct:{correct_source}, Chunk:{correct_chunk}, Answered:{correct_answered}, Cost: ${cost[-1]:.4f}')

            if result.response.is_answered:
                try:
                    judge_count+=1
                    response = await judge(
                        question=question.question,
                        ground_truth_answer=question.ground_truth_answer,
                        retrieved_chunks=[i[1] for i in result.retrived_chunks_score],
                        candidate_answer=result.response.answer,
                        model='gemini-3.1-flash-lite',
                        reasoning_effort='high'
                        )
                    logger.info(response.model_dump_json())
                    logger.info(f"Other Scores for Q{j}: {response.faithfulness_score}, {response.correctness_score}")
                    faith_score.append(response.faithfulness_score)
                    completeness_score.append(response.correctness_score)
                except Exception as e:
                    logger.critical(e)
            else:
                logger.info('Skipped question.')
    finally:
        await close_clients()
        with open('src/scores/scorecard.json','w',encoding='utf-8') as f:
            json.dump({'LLM response (sec)':llm_speed,
                'Retrieve speed (ms)':retreive_speed,
                'Mean simi score': similiary_score_mean,
                'Max simi score': similiary_score_max,
                'Total cost ($)': round(sum(cost),3),
                'Mean Faith Score': round(sum(faith_score)/len(faith_score),2),
                'Mean Correctness Score':round(sum(completeness_score)/len(completeness_score),2),
                'Refusal rate':round((sum(refusal_rate)/len(refusal_rate))*100,2),
                },f,indent=4)
        logger.info(f'LLM response (sec): {llm_speed}\
            \nRetrieve speed (ms): {retreive_speed}\
            \nMean simi score: {similiary_score_mean}\
            \nMax simi score: {similiary_score_max}\
            \nTotal cost: ${round(sum(cost),3)}\
            \nFaith Score: {faith_score}\
            \nCorrectness Score:{completeness_score}\
            \nRefusal rate (The less is better 0% best):{round((sum(refusal_rate)/len(refusal_rate))*100,2)}%\
            \nMissed questions by judge: {judge_count-len(faith_score)}\
            ')

if __name__=='__main__':
    # asyncio.run(main())
    asyncio.run(start_test())
