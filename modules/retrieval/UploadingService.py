import re
import pymupdf
from pathlib import Path
from io import BytesIO
from typing import Any
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload


'''
# ingestion feature(Single Feature)
reading Google Drive urls through Google Drive API
#1 reading folder id
#2 reading files (file name, file id, ...)
#3 downloading file as bytes and transformation to Document()
'''
# core/celery_app.py


BASE_DIR = Path(__file__).resolve().parent
credentials_path = (BASE_DIR /"credentials/documents-ingestion.json")

class DriveApiClient:
    
    SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
    
    def __init__(self, credentials_path:str=credentials_path):
        credentials = (Credentials.from_service_account_file(credentials_path,scopes=self.SCOPES))
        self.client = build("drive","v3",credentials=credentials,cache_discovery=False)
    
    @staticmethod
    def extract_folder_id(url: str) -> str:
        match = re.search(r"/folders/([a-zA-Z0-9_-]+)",url)
        if not match:
            raise ValueError("Invalid Drive Folder URL")

        return match.group(1)
    
       
    def list_files(self,folder_id: str) -> list[dict[str, Any]]:
        response = (
                self.client.files().list(q=f"'{folder_id}' in parents and trashed=false",
                fields="nextPageToken,files(id,name,mimeType,size,modifiedTime)").execute()
                   )
        return response.get("files", [])
   
    def list_pdf_files(self, folder_id: str) -> list[dict]:
        files = self.list_files(folder_id)
        
        return [file for file in files]
    
    # @celery.task(bind=True,autoretry_for=(Exception,),retry_backoff=True,retry_jitter=True,max_retries=5,)
    def download_file(self, file_id: str):

        request = (self.client.files().get_media(fileId=file_id))
        buffer = BytesIO()
        downloader = MediaIoBaseDownload(buffer,request)

        done = False
        while not done:
            status, done = downloader.next_chunk()
            if status:
                print(f"Download progress: "
                    f"{int(status.progress() * 100)}%")
        
        return  pymupdf.open(
                stream=buffer.getvalue(),
                filetype="pdf"
            )



