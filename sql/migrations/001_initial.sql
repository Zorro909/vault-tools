-- Migration 001: Initial Schema
-- vault-tools database schema for pgvector semantic search
--
-- Run with: psql -U vault_user -d vault_tools -f 001_initial.sql

-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- Schema versioning table (tracks applied migrations)
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TIMESTAMPTZ DEFAULT NOW(),
    description TEXT NOT NULL
);

-- Documents table - stores parsed Markdown documents
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,                    -- e.g. "todos/aufgabe"
    path TEXT NOT NULL UNIQUE,              -- Relative path in vault
    doc_type TEXT NOT NULL,                 -- todo|ereignis|geschehnis|taegliche-notiz
    title TEXT NOT NULL,
    content TEXT NOT NULL,                  -- Full text (without Dataview blocks)
    frontmatter JSONB,                      -- Parsed frontmatter as JSON
    links TEXT[],                           -- Wikilinks extracted from content
    token_count INTEGER,                    -- Approximate token count
    file_mtime TIMESTAMPTZ,                 -- File modification time (for incremental indexing)
    indexed_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Chunks table - text chunks for embedding and retrieval
CREATE TABLE IF NOT EXISTS chunks (
    id SERIAL PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_type TEXT NOT NULL,               -- document|section
    section_heading TEXT,                   -- e.g. "## Morgendliche Reflexion" (NULL for document chunks)
    content TEXT NOT NULL,
    embedding vector(1024),                 -- BGE-M3 dense embedding
    sparse_embedding JSONB,                 -- BGE-M3 sparse embedding (term -> weight, for reranking only)
    token_count INTEGER,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes for efficient querying

-- Document lookups
CREATE INDEX IF NOT EXISTS idx_documents_type ON documents(doc_type);
CREATE INDEX IF NOT EXISTS idx_documents_path ON documents(path);
CREATE INDEX IF NOT EXISTS idx_documents_frontmatter ON documents USING GIN(frontmatter);

-- Chunk lookups
CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_chunks_type ON chunks(chunk_type);

-- Vector similarity search (IVFFlat for initial setup, can switch to HNSW later)
-- Note: Index creation requires data, so this is created separately or after initial load
-- Lists parameter: sqrt(rows) is recommended, 100 is reasonable for < 10k documents
CREATE INDEX IF NOT EXISTS idx_chunks_embedding ON chunks
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- Record this migration
INSERT INTO schema_version (version, description)
VALUES (1, 'Initial schema with documents, chunks, and pgvector indexes')
ON CONFLICT (version) DO NOTHING;
