"""Operator CLI. No public registration; passwords are read without echo."""
import argparse,getpass,os
from pathlib import Path
from dotenv import load_dotenv
from .accounts import Accounts

def main():
    load_dotenv(); p=argparse.ArgumentParser(); p.add_argument('action',choices=['create-user']); p.add_argument('email'); a=p.parse_args()
    password=getpass.getpass('Password (12+ characters): ')
    if password!=getpass.getpass('Repeat password: '): p.error('Passwords do not match')
    Accounts(Path(os.getenv('DATA_DIR','data'))).create(a.email,password)
    print('Account created. Sign in using the email and password.')
if __name__=='__main__':main()
