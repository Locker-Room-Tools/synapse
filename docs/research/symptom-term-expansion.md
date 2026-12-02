# Expanding orientation terms from a behavior question

Can local identifier suggestions recover definitions that a model's first query misses? We compared four versions of each first orientation on Synapse 0.6.4. The original terms, their order, path scope, 12-term cap and 800-estimated-token response budget stayed fixed. Each expansion could append up to four terms.

* **Original** used the model's first query verbatim.
* **Split** added unseen components of at least three characters by splitting the original query terms at camel-case and non-alphanumeric boundaries.
* **TF-IDF** ranked production identifiers against the question and original terms using cosine similarity over identifier components.
* **MiniLM** ranked the same identifiers against the same text using a frozen quantized encoder, mean pooling and cosine similarity. Inference ran locally. Neither vocabulary scorer saw source bodies, docstrings or answer keys. [Pinned model](https://huggingface.co/Xenova/all-MiniLM-L6-v2/tree/751bff37182d3f1213fa05d7196b954e230abad9)

## Eight fresh CPython questions

The questions, 26 accepted definitions and eight original queries come from the [relation study](choosing-a-relation.md). The full index supplied 42,692 distinct production names for the vocabulary scorers. Two accepted declarations in Lib/venv were absent from the index. Instrumentation captured the bounded candidate pool before ranking and verified identical serialized responses against uninstrumented calls.

Cells count distinct accepted definitions visible among the primary matches for each question.

| CPython question | Original | Split | TF-IDF | MiniLM |
| --- | ---: | ---: | ---: | ---: |
| Logging across threads | 3 | 3 | 3 | 3 |
| Stopping after a unittest failure | 3 | 1 | 3 | 2 |
| Thread context and executor reuse | 2 | 2 | 2 | 2 |
| Offline virtual environment setup | 2 | 2 | 2 | 2 |
| MIME image detection and encoding | 2 | 2 | 2 | 2 |
| Tar member paths and order | 3 | 3 | 3 | 3 |
| Implicit ZIP parent directories | 3 | 3 | 3 | 3 |
| Multiprocessing queue serialization | 2 | 3 | 2 | 2 |
| Total serialized bytes | 23,362 | 23,594 | 24,043 | 23,802 |

Every original query had at least one primary match. Consequently, zero fresh questions qualified for the prespecified recovery endpoint, which required all accepted definitions to be absent before ranking. Differences in the number of visible definitions measure partial coverage. They do not measure whether an agent answered the question correctly.

## Eight historical Synapse questions

A separate diagnostic replay used all eight questions from a historical panel with five known candidate-pool misses. Each used its original terms and a fresh index of the corresponding pre-fix revision. All ten accepted declaration handles resolved to their archived locations. All 32 instrumented outputs matched their uninstrumented equivalents byte for byte.

| Method | Questions with a target in the pool | Questions with a primary target | New primary hits among five misses | Prior primary hits lost | Total bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 3/8 | 3/8 | 0 | 0 | 17,400 |
| Split | 4/8 | 3/8 | 1 | 1 | 24,067 |
| TF-IDF | 4/8 | 3/8 | 0 | 0 | 22,061 |
| MiniLM | 3/8 | 3/8 | 0 | 0 | 21,154 |

Splitting brought one target into primary position 9 while another fell from position 7 to candidate-pool rank 34. TF-IDF recovered read_symbol_source as a weak match. MiniLM recovered none of the five misses even in the candidate pool. Its three original primary hits moved from ranks 3, 1 and 7 to 7, 5 and 10.

The threshold for an agent trial was two fresh primary recoveries beyond both lexical approaches and no displaced original primary hits. These panels do not establish that result. Keep the current first-query behavior. A future recovery study needs an independent set of questions with verified candidate-pool misses. The historical replay was selected after its miss rate was known.
