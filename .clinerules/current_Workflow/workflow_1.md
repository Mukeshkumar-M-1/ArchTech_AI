# ArchTech RAG v3 - System Architecture and Traceability

## Overview

This document provides a comprehensive overview of the ArchTech RAG v3 system architecture, detailing the components, their interactions, and traceability rules for both backend and frontend agents.

## System Architecture

### Backend Components

1. **main.py** - Central application controller
2. **rag.py** - Requirement indexing and search functionality
3. **llm_handler.py** - LLM document generation
4. **codegen.py** - Code generation from requirements
5. **extractor.py** - Document requirement extraction
6. **config.py** - Configuration settings

### Frontend Components

1. **index.html** - Main UI structure
2. **js/main.js** - Entry point for client-side logic
3. **js/app.js** - Application state management
4. **js/api.js** - API communication layer
5. **js/document-generator.js** - Document generation UI handling
6. **js/traceability.js** - Traceability matrix handling
7. **js/components/outline.js** - Document outline visualization
8. **js/components/ui.js** - UI component management

## Component Interactions

### Backend Traceability Map

```mermaid
graph TD
    main.py --> rag.py
    main.py --> llm_handler.py
    main.py --> codegen.py
    main.py --> extractor.py
    main.py --> config.py
    rag.py --> extractor.py
    rag.py --> config.py
    llm_handler.py --> config.py
    codegen.py --> llm_handler.py
    codegen.py --> config.py
    extractor.py --> config.py
```

### Frontend Traceability Map

```mermaid
graph TD
    index.html --> main.js
    index.html --> app.js
    index.html --> api.js
    index.html --> document-generator.js
    index.html --> traceability.js
    index.html --> outline.js
    index.html --> ui.js
    main.js --> app.js
    main.js --> api.js
    main.js --> document-generator.js
    main.js --> traceability.js
    app.js --> api.js
    document-generator.js --> api.js
    traceability.js --> api.js
```

## API Integration Points

The system communicates through the following API endpoints:

- `/scan` - Requirement scanning
- `/requirements` - Requirement listing
- `/generate-document` - Document generation
- `/generate-document-stream` - Streaming document generation
- `/generate-chain-stream` - Document chain generation
- `/generate-diagram` - Diagram generation
- `/generate-code` - Code generation
- `/traceability` - Traceability matrix

These endpoints are consumed by the frontend through the `api.js` module.

## Agent Implementation Guide

### Backend Agent Responsibilities

1. **Extractor Agent** - Handles document parsing and requirement extraction
2. **RAG Agent** - Manages requirement indexing and search functionality
3. **LLM Handler Agent** - Manages LLM interactions for document generation
4. **Code Generation Agent** - Transforms requirements into source code
5. **Configuration Agent** - Manages system configuration

### Frontend Agent Responsibilities

1. **UI Agent** - Manages the user interface components
2. **API Communication Agent** - Handles all backend communications
3. **Document Generation Agent** - Manages document generation workflows
4. **Traceability Agent** - Manages requirement traceability matrices
5. **State Management Agent** - Maintains application state

## Data Flow

1. **Document Processing Flow**
   - User uploads documents
   - Extractor processes documents into requirements
   - RAG indexes requirements
   - Frontend displays requirements

2. **Document Generation Flow**
   - User selects requirements
   - LLM generates documents based on templates
   - Documents are rendered in frontend

3. **Code Generation Flow**
   - Requirements with protocol information identified
   - CodeGen generates C code files
   - Files are saved to generated_code directory

This architecture provides a clear separation of concerns and well-defined interfaces between components, making it suitable for agent-based implementations.