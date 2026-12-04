import hashlib
import os
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
import config

# 1순위: 외부 Drive/지정 문서 / 2순위(문서가 없을 때): 코드로 만든 샘플 문서
DRIVE_DIR = os.environ.get("RAG_DRIVE_DIR", "")
SEED_DIR = config.POLICY_DOCS_DIR
INDEX_DIR = os.path.join(config.VECTORSTORE_DIR, "policy_faiss")
STAMP_FILE = os.path.join(INDEX_DIR, "fingerprint.txt")
CHUNK_SIZE, CHUNK_OVERLAP = 500, 80
EXTS = (".txt", ".md", ".pdf")
HEADER_KEYS = ("제목", "분류", "출처", "URL", "상태")

_STORE = None
_MODE = None      # "drive" 또는 "seed"
_EMB = None       # 임베딩 모델 재사용용


class E5Embeddings(Embeddings):
    """e5 모델은 문서에 'passage: ', 질문에 'query: ' 접두어를 붙여야 검색 품질이 좋다."""

    def __init__(self):
        from langchain_huggingface import HuggingFaceEmbeddings
        self._base = HuggingFaceEmbeddings(
            model_name=config.EMBED_MODEL,
            encode_kwargs={"normalize_embeddings": True},
        )

    def embed_documents(self, texts):
        return self._base.embed_documents([f"passage: {t}" for t in texts])

    def embed_query(self, text):
        return self._base.embed_query(f"query: {text}")


def _list_files(folder):
    found = []
    if folder and os.path.isdir(folder):
        for root, _, names in os.walk(folder):
            for n in sorted(names):
                if n.lower().endswith(EXTS):
                    found.append(os.path.join(root, n))
    return sorted(found)


def _parse_text(raw):
    """파일 맨 위 '키: 값' 헤더를 메타데이터로, 나머지를 본문으로 분리한다."""
    meta, body, in_header = {}, [], True
    for line in raw.splitlines():
        if in_header and ":" in line and line.split(":", 1)[0].strip() in HEADER_KEYS:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
        else:
            in_header = False
            body.append(line)
    return meta, "\n".join(body).strip()


def _read_file(path):
    if path.lower().endswith(".pdf"):
        try:
            from pypdf import PdfReader
        except ImportError:
            raise RuntimeError("PDF를 읽으려면 pypdf가 필요합니다 (pip install pypdf)")
        pages = [(p.extract_text() or "") for p in PdfReader(path).pages]
        return {}, "\n".join(pages).strip()
    with open(path, encoding="utf-8") as f:
        return _parse_text(f.read())


def _load_from(folder, mode):
    docs = []
    for path in _list_files(folder):
        name = os.path.basename(path)
        try:
            meta, body = _read_file(path)
        except Exception as e:
            print(f"[rag] 읽기 실패(건너뜀) {name}: {e}")
            continue
        if not body:
            print(f"[rag] 내용 없음(건너뜀, 스캔 PDF일 수 있음): {name}")
            continue
        meta.setdefault("제목", os.path.splitext(name)[0])
        if mode == "drive":
            meta.setdefault("상태", "드라이브문서(출처 미표기)")
        else:
            meta.setdefault("상태", "샘플초안")
        meta["file"] = name
        meta["자료모드"] = mode
        docs.append(Document(page_content=body, metadata=meta))
    return docs


def load_documents():
    """외부 Drive 문서가 하나라도 읽히면 그것만 사용, 아니면 샘플 문서로 대체한다."""
    global _MODE
    docs = _load_from(DRIVE_DIR, "drive")
    if docs:
        _MODE = "drive"
        return docs
    if DRIVE_DIR:
        print(f"[rag] Drive 문서 없음({DRIVE_DIR}) → 샘플 문서(기본 지식)로 대체합니다.")
    _MODE = "seed"
    return _load_from(SEED_DIR, "seed")


def get_mode():
    return _MODE


def _fingerprint(docs):
    h = hashlib.sha1()
    h.update(f"{config.EMBED_MODEL}|{CHUNK_SIZE}|{CHUNK_OVERLAP}|{_MODE}".encode())
    for d in docs:
        h.update(d.page_content.encode())
        h.update(str(sorted(d.metadata.items())).encode())
    return h.hexdigest()


def build_or_load(force=False):
    """문서가 그대로면 저장된 인덱스를 불러오고, 바뀌었거나 없으면 새로 만든다."""
    global _STORE, _EMB
    docs = load_documents()
    if not docs:
        raise RuntimeError(f"정책 문서가 없습니다. Drive({DRIVE_DIR}) 또는 샘플({SEED_DIR})을 확인하세요.")
    fp = _fingerprint(docs)
    if _EMB is None:
        _EMB = E5Embeddings()
    emb = _EMB

    if not force and os.path.exists(STAMP_FILE):
        with open(STAMP_FILE, encoding="utf-8") as f:
            saved_fp = f.read()
        if saved_fp == fp:
            try:
                _STORE = FAISS.load_local(INDEX_DIR, emb, allow_dangerous_deserialization=True)
                return _STORE
            except Exception as e:
                print(f"[rag] 저장된 인덱스 로딩 실패, 다시 만듭니다: {e}")

    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks = splitter.split_documents(docs)

    unique = {}                                    # 내용 해시로 중복 제거
    for c in chunks:
        cid = hashlib.sha1((c.metadata["file"] + c.page_content).encode()).hexdigest()
        unique[cid] = c
    ids, final_chunks = list(unique.keys()), list(unique.values())

    _STORE = FAISS.from_documents(final_chunks, emb, ids=ids)   # 항상 새로 생성 → 덮어쓰기
    os.makedirs(INDEX_DIR, exist_ok=True)
    _STORE.save_local(INDEX_DIR)
    with open(STAMP_FILE, "w", encoding="utf-8") as f:
        f.write(fp)
    return _STORE


def search(query, k=4):
    store = _STORE or build_or_load()
    return store.similarity_search_with_score(query, k=k)


def warmup():
    """앱 시작 시 한 번 호출: 모델과 인덱스를 미리 올리고 검색을 한 번 돌려 둔다."""
    build_or_load()
    search("워밍업", k=1)
