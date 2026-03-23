from semantic_search.storage.chroma import ChromaStore
from semantic_search.config import load_config

if __name__ == "__main__":
    config = load_config()
    store = ChromaStore(
        host=config.get("CHROMA_HTTP_HOST"),
        port=config.get("CHROMA_HTTP_PORT"),
        collection_name=config.get("CHROMA_COLLECTION"),
        distance=config.get("CHROMA_DISTANCE")
    )
    
    count = store.collection.count()
    print(f"Total embeddings in ChromaDB collection '{config.get('CHROMA_COLLECTION')}': {count}")
