#!/bin/bash
set -e

# Configuration
PROJECT_DIR="/app/crm-backend"
BACKUP_DIR="/app/crm-backend/backups"
REMOTE_NAME="gdrive"
RETENTION_DAYS=7

# Ensure backup directory exists
mkdir -p "$BACKUP_DIR"

# Generate backup filename with timestamp
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
SNAPSHOT_DIR="$BACKUP_DIR/snapshot_$TIMESTAMP"
COMPRESSED_FILE="$BACKUP_DIR/db_backup_$TIMESTAMP.tar.gz"
trap 'rm -rf "$SNAPSHOT_DIR"' EXIT

mkdir -p "$SNAPSHOT_DIR"

echo "=== Starting Backup: $(date) ==="

# 1. Perform SQLite hot backup for root database files
for db in "$PROJECT_DIR"/crm.db "$PROJECT_DIR"/gladkaya.db "$PROJECT_DIR"/test.db; do
    if [ -f "$db" ]; then
        dbname=$(basename "$db")
        echo "Creating hot copy of $dbname..."
        /usr/bin/sqlite3 "$db" ".backup '$SNAPSHOT_DIR/$dbname'"
    fi
done

# 2. Perform SQLite hot backup for all dynamic tenant databases
shopt -s nullglob
tenant_dbs=("$PROJECT_DIR"/tenants/*.db)
shopt -u nullglob
if [ ${#tenant_dbs[@]} -gt 0 ] || [ -f "$PROJECT_DIR/tenants/registry.yaml" ]; then
    mkdir -p "$SNAPSHOT_DIR/tenants"
fi
for db in "${tenant_dbs[@]}"; do
    if [ -f "$db" ]; then
        dbname=$(basename "$db")
        echo "Creating hot copy of tenants/$dbname..."
        /usr/bin/sqlite3 "$db" ".backup '$SNAPSHOT_DIR/tenants/$dbname'"
    fi
done

# 3. Copy tenant registry, prompts, and knowledge base
if [ -f "$PROJECT_DIR/tenants/registry.yaml" ]; then
    echo "Copying tenants/registry.yaml..."
    cp -a "$PROJECT_DIR/tenants/registry.yaml" "$SNAPSHOT_DIR/tenants/registry.yaml"
fi

if [ -d "$PROJECT_DIR/prompts" ]; then
    echo "Copying prompts..."
    cp -a "$PROJECT_DIR/prompts" "$SNAPSHOT_DIR/prompts"
fi

if [ -d "$PROJECT_DIR/knowledge_base" ]; then
    echo "Copying knowledge_base..."
    cp -a "$PROJECT_DIR/knowledge_base" "$SNAPSHOT_DIR/knowledge_base"
fi

# 4. Package and compress snapshot
echo "Compressing backup files..."
tar -czf "$COMPRESSED_FILE" -C "$SNAPSHOT_DIR" .

# 5. Upload to Google Drive folder using rclone
if command -v /usr/bin/rclone &> /dev/null; then
    echo "Uploading backup to Google Drive..."
    /usr/bin/rclone copy "$COMPRESSED_FILE" "${REMOTE_NAME}:/" || echo "rclone upload failed, local backup kept"
fi

# 6. Clean up local backups older than RETENTION_DAYS
find "$BACKUP_DIR" -name "*.db.gz" -mtime +$RETENTION_DAYS -delete
find "$BACKUP_DIR" -name "*.tar.gz" -mtime +$RETENTION_DAYS -delete

echo "=== Backup Completed Successfully: $(date) ==="
