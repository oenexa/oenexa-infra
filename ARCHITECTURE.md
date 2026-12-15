# Architecture Specification: oenexa-infra

> **Domain:** Platform  
> **Status:** APPROVED & ACTIVE  
> **Classification:** Enterprise Architecture Baseline  

## 1. Domain Purpose & Responsibilities
Infrastructure as Code (IaC) managing cloud providers (Cloudflare, Bare-Metal, VPCs, Firewalls, Kubernetes Clusters)

## 2. Architectural Boundaries & Invariants
- **Single Responsibility:** oenexa-infra manages exclusively its bounded context.
- **Data Sovereignty:** Exclusively owns its datastore (db_oenexa_infra). Zero cross-service database access.
- **Inter-service Communication:** Strictly via REST/gRPC synchronous APIs or CloudEvents asynchronous message bus.
- **Secret Management:** Dynamically fetched via Vault; zero static credentials.

## 3. Component Architecture & Data Flow
```mermaid
flowchart LR
    Client["Client / API Gateway"] -->|"REST / gRPC"| Service["oenexa-infra"]
    Service -->|"Read/Write"| DB[("Private Datastore")]
    Service -->|"CloudEvents"| Kafka["Kafka / NATS Event Bus"]
```
