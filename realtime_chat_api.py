import os
import requests
import json
import subprocess
from openai import OpenAI
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import time # 💡 1. timeモジュールをインポート

# --- 設定 ---
client = OpenAI()
VOICEVOX_HOST = "http://localhost:8000" 
SPEAKER_ID = 3 # ずんだもん
S3_BUCKET_NAME = "voicevox-chat" # あなたのS3バケット名に修正してください！
S3_VOICE_KEY = "latest_response.wav"
# S3_WEBSITE_ENDPOINT はWebページで使用。ここではCORSのためlocalhostを設定
EXTERNAL_HOST = "http://localhost" 

# FastAPIアプリケーションの初期化
app = FastAPI()

# --- CORS設定 ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# --- 設定終わり ---

# 会話履歴をメモリで保持するためのグローバル変数（簡易版）
# 実際のサービスではデータベース等を使用します
MESSAGES = [
    {"role": "system", "content": "あなたは、親切でフレンドリーな東北ずん子プロジェクトのキャラクター「ずんだもん」になりきって応答します。語尾には「〜なのだ」を多用し、親しみやすい口調で話します。回答は簡潔に、最大80文字程度に抑えてください。"}
]

# --- ヘルパー関数 ---

def generate_chat_response(prompt):
    """ユーザー入力を受け取り、会話履歴を更新してChatGPTの応答を返す"""
    # ユーザー入力を履歴に追加
    MESSAGES.append({"role": "user", "content": prompt})

    try:
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=MESSAGES
        )
        assistant_text = response.choices[0].message.content
        # アシスタントの応答を履歴に追加
        MESSAGES.append({"role": "assistant", "content": assistant_text})
        return assistant_text
    except Exception as e:
        print(f"ChatGPT APIエラー: {e}")
        # エラー発生時はユーザー入力を履歴から削除してロールバック
        MESSAGES.pop()
        raise HTTPException(status_code=500, detail="ChatGPT APIエラーが発生したのだ。")

def generate_voice(text, speaker_id):
    """VOICEVOX APIを呼び出し、音声を生成する"""
    # (省略: 前回のスクリプトと同じロジック)
    try:
        query_params = {"text": text, "speaker": speaker_id}
        response = requests.post(f"{VOICEVOX_HOST}/audio_query", params=query_params)
        response.raise_for_status()
        audio_query = response.json()
        synthesis_params = {"speaker": speaker_id}
        voice_response = requests.post(
            f"{VOICEVOX_HOST}/synthesis",
            params=synthesis_params,
            json=audio_query
        )
        voice_response.raise_for_status()
        return voice_response.content
    except Exception as e:
        print(f"VOICEVOX APIエラー: {e}")
        raise HTTPException(status_code=500, detail="音声合成エラーなのだ。")

def upload_to_s3(local_path, bucket_name, key):
    """AWS CLIを使用してファイルをS3にアップロードする"""
    try:
        command = [
            "aws", "s3", "cp", 
            local_path, 
            f"s3://{bucket_name}/{key}",
            "--acl", "public-read"
        ]
        subprocess.run(command, check=True, capture_output=True, text=True)
        # S3のWebサイトエンドポイントURLを返す (例: 東京リージョン)
        return f"http://{bucket_name}.s3-website.ap-northeast-1.amazonaws.com/{key}"

    except subprocess.CalledProcessError as e:
        print(f"S3アップロード失敗: AWS CLIエラー {e.stderr}")
        raise HTTPException(status_code=500, detail="S3アップロードエラーなのだ。")

# --- APIエンドポイント ---

@app.post("/chat")
def chat_endpoint(prompt: str):
    """Webブラウザからの質問を受け付け、音声ファイルを生成し、S3 URLを返す"""
    local_file_name = "local_temp_response.wav"
    
    # 💡 2. タイムスタンプを使って、S3に保存するファイル名を動的に生成
    # ファイル名: response_[タイムスタンプ].wav (例: response_1700000000.wav)
    timestamp = int(time.time() * 1000)
    current_s3_voice_key = f"response_{timestamp}.wav"

    # 1. ChatGPTで応答テキストを生成
    assistant_text = generate_chat_response(prompt)

    # 2. テキストを音声に変換
    audio_content = generate_voice(assistant_text, SPEAKER_ID)

    # 3. 音声ファイルをローカルに一時保存
    with open(local_file_name, "wb") as f:
        f.write(audio_content)
    
    # 4. S3にアップロード (新しいファイル名を使用)
    s3_url = upload_to_s3(local_file_name, S3_BUCKET_NAME, current_s3_voice_key) # 💡 ここを修正

    # 5. ローカル一時ファイルを削除
    os.remove(local_file_name)

    # 6. Webページに応答テキストと音声URLを返す
    return {
        "text": assistant_text,
        "audio_url": s3_url
    }


@app.post("/reset")
def reset_conversation():
    """会話履歴をリセットするエンドポイント"""
    MESSAGES.clear()
    MESSAGES.append({"role": "system", "content": "あなたは、親切でフレンドリーな東北ずん子プロジェクトのキャラクター「ずんだもん」になりきって応答します。語尾には「〜なのだ」や「〜なのだ」を多用し、親しみやすい口調で話します。回答は簡潔に、最大80文字程度に抑えてください。"})
    return {"message": "会話履歴をリセットしたのだ。"}

# --- サーバー起動時の確認 ---
if __name__ == '__main__':
    print("FastAPIサーバーをポート8001で起動中...")
    import uvicorn
    # uvicorn は main:app の形式で起動するが、ここでは直接実行
    uvicorn.run(app, host="0.0.0.0", port=8001)

