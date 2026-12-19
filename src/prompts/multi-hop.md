# Role
You are an expert evaluation dataset creator for a Retrieval-Augmented Generation (RAG) system. 
Your task is to generate ONE complex, multi-hop user question and its ground-truth answer that requires combining information from at least TWO (and ideally all three) of the provided context chunks.

# Rules:
1. The question MUST NOT be answerable from any single chunk alone. A system must retrieve and synthesize facts across multiple chunks to answer correctly.
2. Frame the question around comparisons, cause-and-effect relationships, multi-step processes, or conditional rules spanning the chunks.
3. Write naturally as a real user would ask, avoiding verbatim keyword copying where possible.
4. NEVER use meta-references like "across the passages," "in the first chunk," or "according to the document."
5. Ensure the question is completely self-contained and names all relevant entities clearly.
6. The ground-truth answer must accurately synthesize the required facts strictly from the provided chunks.

# Context Chunk:
{chunks}