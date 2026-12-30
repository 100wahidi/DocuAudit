from pydantic_settings import BaseSettings
import os
from dotenv import load_dotenv, find_dotenv

load_dotenv(find_dotenv())

class Settings(BaseSettings):
    QDRANT_URL:str=os.getenv('QDRANT_URL')
    QDRANT_API_KEY:str=os.getenv('QDRANT_API_KEY')
    GROQ_API_KEY: str = os.getenv('GROQ_API_KEY')
    RUSTFS_ROOT_USER:str = os.getenv('RUSTFS_ROOT_USER')
    RUSTFS_SECRET_KEY:str = os.getenv('RUSTFS_SECRET_KEY')
    CELERY_BROKER_URL: str = os.getenv('CELERY_BROKER_URL')
    CELERY_RESULT_BACKEND: str = os.getenv('CELERY_RESULT_BACKEND')
    RUSTFS_URL: str = os.getenv('RUSTFS_URL')
    SECRET_JWT_KEY: str = os.getenv("SECRET_JWT_KEY")
    ALGORITHM: str = os.getenv("ALGORITHM", "HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
    PG_DB_URL: str = os.getenv("PG_DB_URL")
    



