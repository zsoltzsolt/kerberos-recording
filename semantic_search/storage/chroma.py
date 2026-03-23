import chromadb

class ChromaStore:
    def __init__(self, collection_name, host, port, distance):
        if host and port:
            self.client = chromadb.HttpClient(host=host, port=port)
        else:
            self.client = chromadb.PersistentClient(path="./chroma_db")
            
        self.collection = self.client.get_or_create_collection(
            name = collection_name,
            metadata = {"hnsw:space": distance}
        )

    def add_embedding(self, id, embedding, metadata):
        self.collection.add(
            ids = [id],
            embeddings = [embedding],
            metadatas = [metadata]
        )

    def query(self, embedding, n_results=10, where=None):
        return self.collection.query(
            query_embeddings = [embedding],
            n_results = n_results,
            where = where
        )