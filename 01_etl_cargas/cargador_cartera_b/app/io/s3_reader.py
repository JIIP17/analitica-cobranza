import os, tempfile
import boto3
from botocore.exceptions import ClientError
from app.core.errors import S3ReadError

def parse_s3_uri(s3_uri: str):
    if not s3_uri.startswith("s3://"):
        raise ValueError("URI S3 inválido. Use s3://bucket/key")
    without = s3_uri[5:]
    parts = without.split("/", 1)
    if len(parts) != 2:
        raise ValueError("URI S3 inválido. Debe ser s3://bucket/key")
    return parts[0], parts[1]

def get_object_password_hints(s3_client, bucket: str, key: str):
    meta_pwd = None
    tag_pwd = None
    try:
        head = s3_client.head_object(Bucket=bucket, Key=key)
        md = head.get("Metadata", {}) or {}
        for k in ("password","pass","clave"):
            if k in md:
                meta_pwd = md[k]
                break
    except ClientError:
        pass
    try:
        tags = s3_client.get_object_tagging(Bucket=bucket, Key=key)
        for t in tags.get("TagSet", []):
            if t["Key"].lower() in ("password","pass","clave"):
                tag_pwd = t["Value"]
                break
    except ClientError:
        pass
    return meta_pwd, tag_pwd

def download_to_temp(s3_uri: str, region: str | None = None):
    bucket, key = parse_s3_uri(s3_uri)
    s3 = boto3.client("s3", region_name=region) if region else boto3.client("s3")
    try:
        meta_pwd, tag_pwd = get_object_password_hints(s3, bucket, key)
        fd, tmp_path = tempfile.mkstemp(prefix="cargador_", suffix=".xlsx")
        os.close(fd)
        s3.download_file(bucket, key, tmp_path)
        return tmp_path, {"bucket": bucket, "key": key, "meta_password": meta_pwd, "tag_password": tag_pwd}
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "Unknown")
        if code in ("NoSuchKey", "404"):
            raise S3ReadError(f"No existe el objeto S3: s3://{bucket}/{key}")
        if code in ("AccessDenied","403"):
            raise S3ReadError(f"Acceso denegado al objeto S3: s3://{bucket}/{key}")
        raise S3ReadError(f"Error al leer S3: {e}")
