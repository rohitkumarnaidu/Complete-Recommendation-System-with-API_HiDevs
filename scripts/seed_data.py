#!/usr/bin/env python3
"""Populate the SQLite database with a deterministic, realistic demo dataset.

Usage:
    python scripts/seed_data.py --reset
    python scripts/seed_data.py --db-url sqlite:///demo.db --seed 42
"""

from __future__ import annotations

import argparse
import os
import random
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data.database import DatabaseManager, resolve_database_url  # noqa: E402
from data.models import (  # noqa: E402
    Interaction,
    Item,
    ItemSkill,
    Skill,
    User,
    UserSkill,
    utcnow,
)
from data.repositories import Repositories  # noqa: E402
from engine.ab_testing import ABTestManager  # noqa: E402

# ---------------------------------------------------------------------------
# Skill catalogue (also knowledge-graph nodes)
# ---------------------------------------------------------------------------
SKILLS: list[dict[str, Any]] = [
    {"slug": "python", "name": "Python", "category": "Programming", "prerequisites": [],
     "description": "Programming fundamentals, automation and software craft in Python."},
    {"slug": "sql", "name": "SQL", "category": "Data", "prerequisites": [],
     "description": "Querying, modelling and analysing relational data."},
    {"slug": "statistics", "name": "Statistics", "category": "Data", "prerequisites": [],
     "description": "Probability, inference and experiment design."},
    {"slug": "data-analysis", "name": "Data Analysis", "category": "Data", "prerequisites": ["python", "sql"],
     "description": "Turning raw data into decisions with pandas, SQL and visualization."},
    {"slug": "machine-learning", "name": "Machine Learning", "category": "AI & ML", "prerequisites": ["python", "statistics"],
     "description": "Supervised and unsupervised learning for practical prediction."},
    {"slug": "deep-learning", "name": "Deep Learning", "category": "AI & ML", "prerequisites": ["machine-learning"],
     "description": "Neural networks, training workflows and model evaluation."},
    {"slug": "nlp", "name": "Natural Language Processing", "category": "AI & ML", "prerequisites": ["machine-learning", "python"],
     "description": "Working with text: embeddings, transformers and language applications."},
    {"slug": "web-development", "name": "Web Development", "category": "Web", "prerequisites": [],
     "description": "Building responsive, accessible and performant web experiences."},
    {"slug": "javascript", "name": "JavaScript", "category": "Web", "prerequisites": [],
     "description": "Modern JavaScript for interactive browser and server applications."},
    {"slug": "api-design", "name": "API Design", "category": "Backend", "prerequisites": ["python"],
     "description": "Designing robust, documented and secure HTTP APIs."},
    {"slug": "system-design", "name": "System Design", "category": "Backend", "prerequisites": ["api-design"],
     "description": "Architecting scalable, reliable distributed systems."},
    {"slug": "docker", "name": "Docker", "category": "Cloud & DevOps", "prerequisites": [],
     "description": "Packaging applications into reproducible containers."},
    {"slug": "cloud-computing", "name": "Cloud Computing", "category": "Cloud & DevOps", "prerequisites": ["docker"],
     "description": "Core cloud services, deployment and cost-aware architecture."},
    {"slug": "mlops", "name": "MLOps", "category": "Cloud & DevOps", "prerequisites": ["machine-learning", "docker"],
     "description": "Deploying, monitoring and operating machine-learning systems."},
]

# ---------------------------------------------------------------------------
# Learning item catalogue (44 resources across six categories)
# ---------------------------------------------------------------------------
ITEMS: list[dict[str, Any]] = [
    # Programming
    {"title": "Python Foundations: Syntax to Scripts", "category": "Programming", "difficulty": "beginner",
     "provider": "SkillForge Labs", "duration_minutes": 180, "rating": 4.7, "rating_count": 820, "popularity": 0.92,
     "skills": {"python": 1.0}, "tags": ["python", "basics"], "age_days": 30,
     "description": "Start from zero and write clean, useful Python scripts with variables, loops, functions and files."},
    {"title": "Pythonic Patterns & Packaging", "category": "Programming", "difficulty": "intermediate",
     "provider": "CodeCraft", "duration_minutes": 240, "rating": 4.6, "rating_count": 410, "popularity": 0.76,
     "skills": {"python": 0.9, "docker": 0.2}, "tags": ["python", "clean-code"], "age_days": 60,
     "description": "Level up with comprehensions, typing, virtual environments and installable packages."},
    {"title": "Async Python in Practice", "category": "Programming", "difficulty": "advanced",
     "provider": "CodeCraft", "duration_minutes": 300, "rating": 4.5, "rating_count": 180, "popularity": 0.58,
     "skills": {"python": 1.0, "api-design": 0.3}, "tags": ["python", "async"], "age_days": 120,
     "description": "Build concurrent services with asyncio, task groups and resilient I/O patterns."},
    {"title": "Testing & Clean Code in Python", "category": "Programming", "difficulty": "intermediate",
     "provider": "SkillForge Labs", "duration_minutes": 150, "rating": 4.8, "rating_count": 300, "popularity": 0.68,
     "skills": {"python": 0.9}, "tags": ["python", "testing"], "age_days": 90,
     "description": "Pytest fixtures, refactoring habits and maintainable code reviews."},
    # Data
    {"title": "SQL Foundations: Query Like a Pro", "category": "Data", "difficulty": "beginner",
     "provider": "Northstar Academy", "duration_minutes": 150, "rating": 4.7, "rating_count": 760, "popularity": 0.90,
     "skills": {"sql": 1.0}, "tags": ["sql", "databases"], "age_days": 40,
     "description": "Master SELECT, JOIN, GROUP BY and subqueries through hands-on business questions."},
    {"title": "Statistics for Data Careers", "category": "Data", "difficulty": "beginner",
     "provider": "Northstar Academy", "duration_minutes": 200, "rating": 4.6, "rating_count": 620, "popularity": 0.84,
     "skills": {"statistics": 1.0}, "tags": ["statistics", "probability"], "age_days": 70,
     "description": "Descriptive statistics, distributions, confidence intervals and hypothesis testing."},
    {"title": "Data Analysis with Python & Pandas", "category": "Data", "difficulty": "intermediate",
     "provider": "SkillForge Labs", "duration_minutes": 260, "rating": 4.8, "rating_count": 540, "popularity": 0.86,
     "skills": {"data-analysis": 0.9, "python": 0.7, "sql": 0.2}, "tags": ["pandas", "python", "eda"], "age_days": 45,
     "description": "Clean, reshape and explore real datasets with pandas and visual storytelling."},
    {"title": "SQL Analytics: Window Functions & CTEs", "category": "Data", "difficulty": "intermediate",
     "provider": "Northstar Academy", "duration_minutes": 220, "rating": 4.7, "rating_count": 380, "popularity": 0.74,
     "skills": {"sql": 0.9, "data-analysis": 0.4}, "tags": ["sql", "analytics"], "age_days": 80,
     "description": "Solve ranking, retention and cohort problems with window functions and common table expressions."},
    {"title": "Statistical Experiments & A/B Testing", "category": "Data", "difficulty": "advanced",
     "provider": "Northstar Academy", "duration_minutes": 190, "rating": 4.6, "rating_count": 210, "popularity": 0.65,
     "skills": {"statistics": 0.9, "data-analysis": 0.4}, "tags": ["statistics", "experimentation"], "age_days": 100,
     "description": "Design trustworthy experiments, choose metrics and interpret significance responsibly."},
    {"title": "Data Storytelling & Dashboards", "category": "Data", "difficulty": "beginner",
     "provider": "Forge Studio", "duration_minutes": 140, "rating": 4.5, "rating_count": 290, "popularity": 0.70,
     "skills": {"data-analysis": 0.7, "sql": 0.2, "statistics": 0.2}, "tags": ["visualization", "storytelling"], "age_days": 55,
     "description": "Turn analysis into clear narratives and decision-ready dashboards."},
    {"title": "Data Wrangling with SQL & Python", "category": "Data", "difficulty": "intermediate",
     "provider": "Forge Studio", "duration_minutes": 210, "rating": 4.4, "rating_count": 330, "popularity": 0.72,
     "skills": {"sql": 0.6, "python": 0.5, "data-analysis": 0.6}, "tags": ["etl", "sql", "python"], "age_days": 110,
     "description": "Blend SQL and Python to profile, clean and join messy production data."},
    {"title": "Analytics Capstone: E-commerce Funnel", "category": "Data", "difficulty": "advanced",
     "provider": "Northstar Academy", "duration_minutes": 360, "rating": 4.7, "rating_count": 160, "popularity": 0.60,
     "skills": {"data-analysis": 0.8, "sql": 0.5, "statistics": 0.4}, "tags": ["capstone", "analytics"], "age_days": 140,
     "description": "End-to-end funnel analysis: define metrics, query data and present recommendations."},
    # AI & ML
    {"title": "Machine Learning Foundations", "category": "AI & ML", "difficulty": "intermediate",
     "provider": "Studio ML", "duration_minutes": 300, "rating": 4.8, "rating_count": 700, "popularity": 0.89,
     "skills": {"machine-learning": 0.9, "python": 0.5, "statistics": 0.5}, "tags": ["ml", "fundamentals"], "age_days": 50,
     "description": "Understand the ML workflow: features, losses, evaluation and overfitting."},
    {"title": "Supervised Learning in Practice", "category": "AI & ML", "difficulty": "intermediate",
     "provider": "Studio ML", "duration_minutes": 280, "rating": 4.7, "rating_count": 420, "popularity": 0.80,
     "skills": {"machine-learning": 1.0, "python": 0.5, "statistics": 0.3}, "tags": ["ml", "regression", "classification"], "age_days": 65,
     "description": "Build, validate and tune regression and classification models on real tabular data."},
    {"title": "Deep Learning with Neural Networks", "category": "AI & ML", "difficulty": "intermediate",
     "provider": "Studio ML", "duration_minutes": 330, "rating": 4.7, "rating_count": 360, "popularity": 0.77,
     "skills": {"deep-learning": 0.9, "machine-learning": 0.5, "python": 0.3}, "tags": ["deep-learning", "neural-networks"], "age_days": 75,
     "description": "Train feed-forward and convolutional networks with practical regularization techniques."},
    {"title": "NLP with Transformers", "category": "AI & ML", "difficulty": "advanced",
     "provider": "Studio ML", "duration_minutes": 300, "rating": 4.6, "rating_count": 240, "popularity": 0.69,
     "skills": {"nlp": 0.9, "deep-learning": 0.5, "machine-learning": 0.3}, "tags": ["nlp", "transformers"], "age_days": 40,
     "description": "Fine-tune transformer models for classification, extraction and generation tasks."},
    {"title": "Practical ML with Scikit-learn", "category": "AI & ML", "difficulty": "beginner",
     "provider": "SkillForge Labs", "duration_minutes": 180, "rating": 4.8, "rating_count": 580, "popularity": 0.82,
     "skills": {"python": 0.5, "machine-learning": 0.9, "statistics": 0.3}, "tags": ["scikit-learn", "python"], "age_days": 35,
     "description": "A gentle, hands-on introduction to training and evaluating models with scikit-learn."},
    {"title": "ML Experiment Tracking & Deployment", "category": "AI & ML", "difficulty": "intermediate",
     "provider": "CloudWorks", "duration_minutes": 220, "rating": 4.5, "rating_count": 190, "popularity": 0.62,
     "skills": {"mlops": 0.8, "machine-learning": 0.5, "docker": 0.3}, "tags": ["mlops", "deployment"], "age_days": 60,
     "description": "Track experiments, package models and ship reproducible prediction services."},
    {"title": "Deep Learning Capstone: Image Classifier", "category": "AI & ML", "difficulty": "advanced",
     "provider": "Studio ML", "duration_minutes": 360, "rating": 4.6, "rating_count": 140, "popularity": 0.58,
     "skills": {"deep-learning": 0.8, "python": 0.4, "mlops": 0.3}, "tags": ["capstone", "computer-vision"], "age_days": 130,
     "description": "Design, train, evaluate and deploy an image classifier end to end."},
    {"title": "NLP Foundations: Text to Features", "category": "AI & ML", "difficulty": "intermediate",
     "provider": "Studio ML", "duration_minutes": 210, "rating": 4.5, "rating_count": 170, "popularity": 0.60,
     "skills": {"nlp": 0.8, "machine-learning": 0.4, "python": 0.4}, "tags": ["nlp", "embeddings"], "age_days": 95,
     "description": "Tokenization, classical text features and embeddings for language applications."},
    {"title": "Reinforcement Learning Primer", "category": "AI & ML", "difficulty": "advanced",
     "provider": "Studio ML", "duration_minutes": 240, "rating": 4.4, "rating_count": 110, "popularity": 0.52,
     "skills": {"machine-learning": 0.7, "deep-learning": 0.6, "statistics": 0.3}, "tags": ["rl", "advanced"], "age_days": 160,
     "description": "Explore Markov decision processes, Q-learning and policy gradients."},
    # Web
    {"title": "Modern Web Development Bootcamp", "category": "Web", "difficulty": "beginner",
     "provider": "PixelWorks", "duration_minutes": 300, "rating": 4.6, "rating_count": 540, "popularity": 0.85,
     "skills": {"web-development": 0.9, "javascript": 0.6}, "tags": ["html", "css", "web"], "age_days": 50,
     "description": "Build and deploy your first responsive websites with modern HTML, CSS and JavaScript."},
    {"title": "JavaScript Essentials", "category": "Web", "difficulty": "beginner",
     "provider": "PixelWorks", "duration_minutes": 180, "rating": 4.7, "rating_count": 610, "popularity": 0.86,
     "skills": {"javascript": 1.0, "web-development": 0.3}, "tags": ["javascript", "basics"], "age_days": 42,
     "description": "Variables, functions, arrays, objects and the DOM explained through mini projects."},
    {"title": "Responsive UI with Modern CSS", "category": "Web", "difficulty": "beginner",
     "provider": "PixelWorks", "duration_minutes": 150, "rating": 4.5, "rating_count": 380, "popularity": 0.72,
     "skills": {"web-development": 0.8, "javascript": 0.2}, "tags": ["css", "responsive"], "age_days": 80,
     "description": "Layout systems, design tokens and accessible responsive components."},
    {"title": "JavaScript Beyond the Basics", "category": "Web", "difficulty": "intermediate",
     "provider": "PixelWorks", "duration_minutes": 210, "rating": 4.6, "rating_count": 320, "popularity": 0.70,
     "skills": {"javascript": 0.9, "web-development": 0.4}, "tags": ["javascript", "async"], "age_days": 70,
     "description": "Closures, promises, modules and modern browser APIs."},
    {"title": "Full-Stack Web APIs", "category": "Web", "difficulty": "intermediate",
     "provider": "CodeCraft", "duration_minutes": 280, "rating": 4.6, "rating_count": 250, "popularity": 0.66,
     "skills": {"web-development": 0.6, "javascript": 0.4, "api-design": 0.7}, "tags": ["fullstack", "api"], "age_days": 85,
     "description": "Connect frontend interfaces to backend APIs with authentication and validation."},
    {"title": "Accessible & Performant Frontends", "category": "Web", "difficulty": "advanced",
     "provider": "PixelWorks", "duration_minutes": 200, "rating": 4.7, "rating_count": 160, "popularity": 0.57,
     "skills": {"web-development": 0.8, "javascript": 0.5}, "tags": ["accessibility", "performance"], "age_days": 120,
     "description": "Audit accessibility, measure Core Web Vitals and ship fast user experiences."},
    {"title": "Web Security Fundamentals", "category": "Web", "difficulty": "intermediate",
     "provider": "CodeCraft", "duration_minutes": 180, "rating": 4.5, "rating_count": 200, "popularity": 0.61,
     "skills": {"web-development": 0.7, "system-design": 0.3, "api-design": 0.3}, "tags": ["security", "web"], "age_days": 105,
     "description": "Threat modelling, OWASP basics, secure sessions and safe API integration."},
    # Backend
    {"title": "API Design Fundamentals", "category": "Backend", "difficulty": "beginner",
     "provider": "CodeCraft", "duration_minutes": 180, "rating": 4.7, "rating_count": 430, "popularity": 0.81,
     "skills": {"api-design": 0.9, "web-development": 0.2}, "tags": ["api", "rest"], "age_days": 60,
     "description": "Resources, status codes, validation and documentation for clean HTTP APIs."},
    {"title": "Building REST APIs with Python", "category": "Backend", "difficulty": "intermediate",
     "provider": "CodeCraft", "duration_minutes": 240, "rating": 4.8, "rating_count": 510, "popularity": 0.83,
     "skills": {"api-design": 0.8, "python": 0.7, "sql": 0.3}, "tags": ["fastapi", "rest", "python"], "age_days": 45,
     "description": "Design and implement production-ready REST services with FastAPI and a database."},
    {"title": "System Design Essentials", "category": "Backend", "difficulty": "intermediate",
     "provider": "Northstar Academy", "duration_minutes": 270, "rating": 4.7, "rating_count": 390, "popularity": 0.78,
     "skills": {"system-design": 0.8, "api-design": 0.4, "cloud-computing": 0.2}, "tags": ["system-design", "architecture"], "age_days": 75,
     "description": "Estimate scale, choose components and reason about trade-offs in real designs."},
    {"title": "Databases for Backend Engineers", "category": "Backend", "difficulty": "intermediate",
     "provider": "Northstar Academy", "duration_minutes": 210, "rating": 4.6, "rating_count": 280, "popularity": 0.69,
     "skills": {"sql": 0.8, "system-design": 0.4}, "tags": ["databases", "indexes"], "age_days": 90,
     "description": "Indexes, transactions, query plans and data modelling for services."},
    {"title": "Microservices & Event-Driven Architecture", "category": "Backend", "difficulty": "advanced",
     "provider": "CloudWorks", "duration_minutes": 300, "rating": 4.6, "rating_count": 180, "popularity": 0.63,
     "skills": {"system-design": 0.9, "api-design": 0.4, "docker": 0.4}, "tags": ["microservices", "events"], "age_days": 110,
     "description": "Boundaries, messaging, resilience and operational trade-offs of distributed services."},
    {"title": "Scaling Distributed Systems", "category": "Backend", "difficulty": "advanced",
     "provider": "CloudWorks", "duration_minutes": 330, "rating": 4.5, "rating_count": 130, "popularity": 0.56,
     "skills": {"system-design": 1.0, "cloud-computing": 0.4}, "tags": ["distributed-systems", "scalability"], "age_days": 150,
     "description": "Consensus, partitioning, caching and failure handling at scale."},
    {"title": "GraphQL APIs in Practice", "category": "Backend", "difficulty": "intermediate",
     "provider": "CodeCraft", "duration_minutes": 200, "rating": 4.5, "rating_count": 190, "popularity": 0.60,
     "skills": {"api-design": 0.7, "python": 0.3, "web-development": 0.2}, "tags": ["graphql", "api"], "age_days": 85,
     "description": "Schema design, resolvers, pagination and performance for GraphQL services."},
    {"title": "Backend Testing & Observability", "category": "Backend", "difficulty": "intermediate",
     "provider": "CodeCraft", "duration_minutes": 180, "rating": 4.6, "rating_count": 150, "popularity": 0.58,
     "skills": {"api-design": 0.5, "python": 0.4, "docker": 0.2, "system-design": 0.3}, "tags": ["testing", "observability"], "age_days": 65,
     "description": "Contract tests, tracing, structured logs and alerting that engineers actually use."},
    # Cloud & DevOps
    {"title": "Docker & Containers from Scratch", "category": "Cloud & DevOps", "difficulty": "beginner",
     "provider": "CloudWorks", "duration_minutes": 180, "rating": 4.8, "rating_count": 520, "popularity": 0.84,
     "skills": {"docker": 0.95, "cloud-computing": 0.2}, "tags": ["docker", "containers"], "age_days": 45,
     "description": "Images, layers, volumes and compose files for reproducible local and production environments."},
    {"title": "Cloud Computing Foundations", "category": "Cloud & DevOps", "difficulty": "beginner",
     "provider": "CloudWorks", "duration_minutes": 200, "rating": 4.7, "rating_count": 470, "popularity": 0.80,
     "skills": {"cloud-computing": 0.9, "docker": 0.2}, "tags": ["cloud", "fundamentals"], "age_days": 55,
     "description": "Compute, storage, networking and identity basics across modern cloud platforms."},
    {"title": "CI/CD Pipelines in Practice", "category": "Cloud & DevOps", "difficulty": "intermediate",
     "provider": "CloudWorks", "duration_minutes": 210, "rating": 4.6, "rating_count": 260, "popularity": 0.68,
     "skills": {"docker": 0.6, "cloud-computing": 0.5, "api-design": 0.2}, "tags": ["ci-cd", "automation"], "age_days": 70,
     "description": "Automated builds, tests, deployments and rollback strategies for small teams."},
    {"title": "Kubernetes for Application Teams", "category": "Cloud & DevOps", "difficulty": "advanced",
     "provider": "CloudWorks", "duration_minutes": 280, "rating": 4.6, "rating_count": 230, "popularity": 0.67,
     "skills": {"docker": 0.6, "cloud-computing": 0.7, "system-design": 0.2}, "tags": ["kubernetes", "orchestration"], "age_days": 95,
     "description": "Deployments, services, probes, autoscaling and practical cluster operations."},
    {"title": "MLOps: From Notebook to Production", "category": "Cloud & DevOps", "difficulty": "intermediate",
     "provider": "CloudWorks", "duration_minutes": 300, "rating": 4.7, "rating_count": 220, "popularity": 0.66,
     "skills": {"mlops": 0.9, "docker": 0.4, "machine-learning": 0.4, "cloud-computing": 0.2}, "tags": ["mlops", "deployment"], "age_days": 65,
     "description": "Package, serve, version and monitor machine-learning models in production."},
    {"title": "Cloud Architecture & Cost Optimization", "category": "Cloud & DevOps", "difficulty": "advanced",
     "provider": "CloudWorks", "duration_minutes": 260, "rating": 4.5, "rating_count": 140, "popularity": 0.57,
     "skills": {"cloud-computing": 0.85, "system-design": 0.5, "docker": 0.2}, "tags": ["architecture", "cost"], "age_days": 125,
     "description": "Design resilient cloud workloads and control spend without hurting reliability."},
    {"title": "Model Monitoring & Data Pipelines", "category": "Cloud & DevOps", "difficulty": "advanced",
     "provider": "CloudWorks", "duration_minutes": 240, "rating": 4.6, "rating_count": 120, "popularity": 0.55,
     "skills": {"mlops": 0.8, "data-analysis": 0.4, "cloud-computing": 0.3, "machine-learning": 0.4}, "tags": ["mlops", "monitoring"], "age_days": 100,
     "description": "Detect drift, monitor model quality and build reliable feature/data pipelines."},
    {"title": "Infrastructure as Code with Terraform", "category": "Cloud & DevOps", "difficulty": "intermediate",
     "provider": "CloudWorks", "duration_minutes": 220, "rating": 4.6, "rating_count": 170, "popularity": 0.60,
     "skills": {"cloud-computing": 0.7, "docker": 0.4, "system-design": 0.2}, "tags": ["terraform", "iac"], "age_days": 85,
     "description": "Provision repeatable cloud infrastructure with modules, state and review workflows."},
]

# ---------------------------------------------------------------------------
# Learners: 40 profiles across five career tracks (5 cold-start users)
# ---------------------------------------------------------------------------
TRACKS: dict[str, dict[str, Any]] = {
    "Data Analyst": {
        "desired_skills": ["sql", "data-analysis", "statistics", "python"],
        "preferred_categories": ["Data", "Programming"],
    },
    "ML Engineer": {
        "desired_skills": ["python", "machine-learning", "deep-learning", "mlops"],
        "preferred_categories": ["AI & ML", "Programming", "Cloud & DevOps"],
    },
    "Backend Engineer": {
        "desired_skills": ["python", "api-design", "system-design", "sql"],
        "preferred_categories": ["Backend", "Programming"],
    },
    "Web Developer": {
        "desired_skills": ["web-development", "javascript", "api-design"],
        "preferred_categories": ["Web", "Backend"],
    },
    "Cloud Engineer": {
        "desired_skills": ["cloud-computing", "docker", "mlops", "system-design"],
        "preferred_categories": ["Cloud & DevOps", "Backend"],
    },
}

USER_NAMES: list[str] = [
    "Aarav Sharma", "Maya Chen", "Liam O'Connor", "Sofia Alvarez", "Noah Williams",
    "Priya Patel", "Ethan Brown", "Zara Khan", "Lucas Martin", "Aisha Bello",
    "Mateo Garcia", "Chloe Dubois", "Arjun Mehta", "Hannah Kim", "Diego Torres",
    "Fatima Zahra", "Oliver Smith", "Nina Petrova", "Kwame Mensah", "Elena Rossi",
    "Rohan Gupta", "Leila Haddad", "Jack Wilson", "Mei Lin", "Samuel Adeyemi",
    "Isabella Costa", "Yusuf Demir", "Grace Okafor", "Tomás Silva", "Anika Rao",
    "Ben Carter", "Lina Nguyen", "Omar Farouk", "Emma Johansson", "Carlos Mendoza",
    "Divya Iyer", "Felix Wagner", "Nora Hassan", "Jonas Berg", "Riya Kapoor",
]
LEVEL_PATTERN = ["beginner", "beginner", "intermediate", "intermediate", "advanced",
                 "beginner", "intermediate", "intermediate"]
COLD_USER_POSITIONS = {7, 15, 23, 31, 38}  # 0-based indices among the 40 users
EXTRA_SKILLS_BY_TRACK: dict[str, list[str]] = {
    "Data Analyst": ["machine-learning", "web-development"],
    "ML Engineer": ["statistics", "data-analysis", "docker"],
    "Backend Engineer": ["docker", "cloud-computing", "javascript"],
    "Web Developer": ["javascript", "system-design", "python"],
    "Cloud Engineer": ["api-design", "system-design", "python"],
}


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def seed_database(db: DatabaseManager, *, reset: bool = False, seed: int = 42) -> dict[str, Any]:
    """Create tables and populate the demo dataset.

    Returns a summary dict. If the database already has users and ``reset`` is
    false, existing data is left untouched.
    """
    if reset:
        db.drop_tables()
    db.create_tables()

    existing_users = 0
    with db.read_session() as session:
        existing_users = Repositories(session).users.count()
    if existing_users > 0:
        with db.read_session() as session:
            repos = Repositories(session)
            summary = {
                "skipped": True,
                "users": repos.users.count(),
                "skills": repos.skills.count(),
                "items": repos.items.count(),
                "item_skills": repos.item_skills.count(),
                "user_skills": repos.skills.count_user_skills(),
                "interactions": repos.interactions.count(),
            }
        return summary

    rng = random.Random(seed)
    now = utcnow()
    metrics: dict[str, Any] = {"skipped": False, "seed": seed}

    with db.session_scope() as session:
        repos = Repositories(session)

        # 1. Skills -----------------------------------------------------------
        skill_by_slug: dict[str, Skill] = {}
        for order, spec in enumerate(SKILLS):
            skill = Skill(
                name=spec["name"],
                slug=spec["slug"],
                category=spec["category"],
                description=spec["description"],
                prerequisites=list(spec["prerequisites"]),
            )
            session.add(skill)
            session.flush()
            skill_by_slug[spec["slug"]] = skill
        metrics["skills"] = len(skill_by_slug)

        # 2. Items + item_skills ---------------------------------------------
        items_created: list[Item] = []
        item_skill_count = 0
        for order, spec in enumerate(ITEMS):
            created_at = now - timedelta(days=spec["age_days"], hours=order)
            item = Item(
                title=spec["title"],
                description=spec["description"],
                category=spec["category"],
                difficulty=spec["difficulty"],
                provider=spec["provider"],
                duration_minutes=spec["duration_minutes"],
                rating=spec["rating"],
                rating_count=spec["rating_count"],
                popularity=spec["popularity"],
                tags=list(spec["tags"]),
                is_active=True,
                created_at=created_at,
            )
            session.add(item)
            session.flush()
            for slug, weight in spec["skills"].items():
                if slug not in skill_by_slug:
                    raise ValueError(f"Item {spec['title']!r} references unknown skill {slug!r}")
                session.add(ItemSkill(item_id=item.id, skill_id=skill_by_slug[slug].id, weight=float(weight)))
                item_skill_count += 1
            items_created.append(item)
        session.flush()
        metrics["items"] = len(items_created)
        metrics["item_skills"] = item_skill_count

        # 3. Users + user_skills ---------------------------------------------
        tracks = list(TRACKS)
        users_created: list[User] = []
        user_specs: list[dict[str, Any]] = []
        for index, name in enumerate(USER_NAMES):
            track_name = tracks[index % len(tracks)]
            track = TRACKS[track_name]
            level = LEVEL_PATTERN[index % len(LEVEL_PATTERN)]
            email = name.lower().replace("'", "").replace(" ", ".").replace("á", "a").replace("é", "e") + "@example.com"
            # Ensure unique emails even if transliteration collides.
            email = email.replace("tomás", "tomas").replace("ó", "o")
            if index == 38:
                email = "jonas.berg@example.com"
            user = User(
                name=name,
                email=email,
                role="learner",
                experience_level=level,
                desired_role=track_name,
                desired_skills=list(track["desired_skills"]),
                preferred_categories=list(track["preferred_categories"]),
                created_at=now - timedelta(days=120 - index),
            )
            session.add(user)
            session.flush()
            users_created.append(user)
            user_specs.append(
                {
                    "index": index,
                    "track": track_name,
                    "level": level,
                    "is_cold": index in COLD_USER_POSITIONS,
                }
            )
            base_proficiency = {"beginner": 0.20, "intermediate": 0.48, "advanced": 0.76}[level]
            base_interest = {"beginner": 0.85, "intermediate": 0.82, "advanced": 0.78}[level]
            for position, slug in enumerate(track["desired_skills"]):
                session.add(
                    UserSkill(
                        user_id=user.id,
                        skill_id=skill_by_slug[slug].id,
                        proficiency=_clamp(base_proficiency + 0.04 * ((index + position) % 3 - 1)),
                        interest=_clamp(base_interest + 0.05 * ((index + position) % 4 - 1)),
                        source="profile",
                    )
                )
            for position, slug in enumerate(EXTRA_SKILLS_BY_TRACK[track_name][:2]):
                if slug not in track["desired_skills"]:
                    session.add(
                        UserSkill(
                            user_id=user.id,
                            skill_id=skill_by_slug[slug].id,
                            proficiency=_clamp(base_proficiency * 0.6),
                            interest=_clamp(0.45 + 0.08 * ((index + position) % 4)),
                            source="inferred",
                        )
                    )
        session.flush()
        metrics["users"] = len(users_created)
        metrics["cold_start_users"] = len(COLD_USER_POSITIONS)

        # 4. Interactions -----------------------------------------------------
        ab_manager = ABTestManager()
        interaction_count = 0
        positive_events = negative_events = 0
        item_by_id = {item.id: item for item in items_created}
        item_skills_by_item: dict[int, dict[str, float]] = {}
        for item, spec in zip(items_created, ITEMS):
            item_skills_by_item[item.id] = dict(spec["skills"])

        for user, spec in zip(users_created, user_specs):
            if spec["is_cold"]:
                continue
            track = TRACKS[spec["track"]]
            desired = set(track["desired_skills"])
            preferred_categories = set(track["preferred_categories"])
            level = spec["level"]
            variant = ab_manager.assign(user.id)

            # Relevance-weighted sampling without replacement gives each learner
            # a realistic, track-aligned history with a little exploration.
            weights: list[float] = []
            for item in items_created:
                skill_map = item_skills_by_item[item.id]
                overlap = sum(skill_map.get(slug, 0.0) for slug in desired)
                relevance = 0.10 + 1.55 * overlap
                if item.category in preferred_categories:
                    relevance += 0.55
                relevance += 0.25 * item.popularity
                if item.difficulty == level:
                    relevance += 0.30
                elif item.difficulty == "advanced" and level == "beginner":
                    relevance *= 0.45
                weights.append(max(0.02, relevance))

            history_length = rng.randint(10, 14)
            chosen_indices: list[int] = []
            pool = list(range(len(items_created)))
            pool_weights = list(weights)
            for _ in range(min(history_length, len(pool))):
                total = sum(pool_weights)
                threshold = rng.random() * total
                cumulative = 0.0
                picked_position = 0
                for position, weight in enumerate(pool_weights):
                    cumulative += weight
                    if cumulative >= threshold:
                        picked_position = position
                        break
                chosen_indices.append(pool.pop(picked_position))
                pool_weights.pop(picked_position)
            chosen_indices.sort()

            event_time = now - timedelta(days=rng.randint(55, 95), hours=rng.randint(0, 20))
            for item_index in chosen_indices:
                item = items_created[item_index]
                skill_map = item_skills_by_item[item.id]
                overlap = sum(skill_map.get(slug, 0.0) for slug in desired)
                mismatch = overlap < 0.35
                event_time += timedelta(hours=rng.randint(4, 30))

                def add_event(
                    itype: str,
                    weight_value: float | None = None,
                    minutes_offset: int = 0,
                    context: dict[str, Any] | None = None,
                ) -> None:
                    nonlocal interaction_count, positive_events, negative_events, event_time
                    event_time += timedelta(minutes=minutes_offset)
                    # Keep timestamps in the past even if the loop runs long.
                    if event_time > now:
                        event_time = now - timedelta(minutes=rng.randint(1, 500))
                    interaction = Interaction(
                        user_id=user.id,
                        item_id=item.id,
                        interaction_type=itype,
                        value=weight_value,
                        variant=variant,
                        context=context or {"source": "seed", "track": spec["track"]},
                        created_at=event_time,
                    )
                    session.add(interaction)
                    interaction_count += 1
                    computed_weight = interaction.weight
                    if computed_weight > 0:
                        positive_events += 1
                    elif computed_weight < 0:
                        negative_events += 1

                add_event("view", minutes_offset=0)
                roll = rng.random()
                if mismatch and roll < 0.35:
                    add_event(rng.choice(["skip", "dislike"]), minutes_offset=rng.randint(1, 4))
                    continue
                if roll < 0.33:
                    add_event("like", minutes_offset=rng.randint(2, 10))
                elif roll < 0.58:
                    add_event("enroll", minutes_offset=rng.randint(3, 20))
                    add_event(rng.choice(["complete", "like"]), minutes_offset=rng.randint(60, 600))
                elif roll < 0.72:
                    add_event("bookmark", minutes_offset=rng.randint(2, 8))
                elif roll < 0.90:
                    rating = rng.choice([4.0, 4.0, 5.0, 5.0, 3.0]) if not mismatch else rng.choice([2.0, 3.0, 4.0])
                    add_event("rate", weight_value=rating, minutes_offset=rng.randint(30, 240))
                else:
                    add_event("click", minutes_offset=rng.randint(1, 5))

            # Add one or two exploratory negative events for most warm users.
            unrelated = [
                item for item in items_created
                if item.category not in preferred_categories
                and sum(item_skills_by_item[item.id].get(slug, 0.0) for slug in desired) < 0.3
            ]
            if unrelated and rng.random() < 0.65:
                for item in rng.sample(unrelated, k=min(len(unrelated), rng.choice([1, 2]))):
                    event_time += timedelta(hours=rng.randint(6, 40))
                    if event_time > now:
                        event_time = now - timedelta(minutes=rng.randint(1, 300))
                    add_event("view", minutes_offset=0)
                    add_event(rng.choice(["skip", "dislike"]), minutes_offset=rng.randint(1, 5))

        metrics["interactions"] = interaction_count
        metrics["positive_events"] = positive_events
        metrics["negative_events"] = negative_events

    with db.read_session() as session:
        repos = Repositories(session)
        metrics["user_skills"] = repos.skills.count_user_skills()
        metrics["users"] = repos.users.count()
        metrics["interactions"] = repos.interactions.count()
        metrics["variants"] = {
            "control": repos.interactions.count_for_variant("control"),
            "treatment": repos.interactions.count_for_variant("treatment"),
        }
    return metrics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the SkillForge demo database")
    parser.add_argument("--reset", action="store_true", help="Drop and recreate all six tables before seeding")
    parser.add_argument("--db-url", default=os.getenv("DATABASE_URL"), help="SQLAlchemy database URL")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for deterministic data")
    args = parser.parse_args(argv)

    db_url = resolve_database_url(args.db_url)
    db = DatabaseManager(db_url)
    summary = seed_database(db, reset=args.reset, seed=args.seed)
    if summary.get("skipped"):
        print(f"Database already contains {summary.get('users', 0)} users; nothing seeded. Use --reset to rebuild.")
    else:
        print("Seed complete:")
        for key in ("users", "skills", "items", "item_skills", "user_skills", "interactions",
                    "cold_start_users", "positive_events", "negative_events", "variants"):
            print(f"  {key}: {summary.get(key)}")
    print(f"Database URL: {db_url}")
    db.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
