from pydantic import BaseModel, Field

class InputText(BaseModel):
    prompt: str
    model: str = 'gemini-3.5-flash-lite'
    reasoning_effort: str = 'minimal'

class Citation(BaseModel):
    source: str = Field(description='Source of the pdf / document.')
    page_number: int = Field(description='Page number of the chunk / from where information is used.')

class GeminiFormat(BaseModel):
    answer:str = Field(description="Answer for user question.")
    is_answered: bool = Field(description="Return true if answered from pdfs or can be answerd by given chunks. Else false.")
    citations : list[Citation] = Field(description='List of citations used.')

class ResponseWithUsage(BaseModel):
    response: GeminiFormat = GeminiFormat(answer = 'Ask a proper question related to the subject.', is_answered = False, citations=[])
    prompt_tokens: int = 0
    completion_tokens: int = 0
    system_prompt: str = None
    model:str = ""
    retrived_chunks_score: list = []    
    retrieval_ms: float = 0
    llm_ms: float = 0

class question_format(BaseModel):
    question: str = Field(description="Created question.")
    ground_truth_answer: str = Field(description="Actual answer from the chunks.")
    question_type: str = Field(description="Type of question from = [factoid,multi-hop,unanswerable]")
    source_document: str = Field(description="The source of the document.")
    chunk_indices: list[int] = Field(description='Indices of chunk. Usually only one.')

class judgeFormat(BaseModel):
    reason: str = Field(description='1-2 concise sentences comparing the answer against both the ground truth and retrieved chunks')
    correctness_score: int = Field(description='(1 to 5): Accuracy & completeness vs. ground_truth_answer')
    faithfulness_score: int = Field(description='(1 to 5): Groundedness strictly vs. the retrieved chunks (penalize outside knowledge even if true)')
 
class Chunk(BaseModel):
    text: str
    source: str
    page_number: int
    chunk_index: int

# Exceptions
class ModelError(Exception):
    def __init__(self,message):
        self.message=message
    def __str__(self):
        return self.message

class QdrantClientError(Exception):
    def __init__(self,message):
        self.message=message
    def __str__(self):
        return self.message
