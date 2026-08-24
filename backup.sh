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
BACKUP_TAR="$BACKUP_DIR/db_backup_$TIMESTAMP.tar"

echo "=== Starting Backup: $(date) ==="

# 1. Perform SQLite hot backup for all database files
for db in "$PROJECT_DIR"/crm.db "$PROJECT_DIR"/gladkaya.db "$PROJECT_DIR"/forma.db "$PROJECT_DIR"/it_school.db; do
    if [ -f "$db" ]; then
        dbname=$(basename "$db")
        echo "Creating hot copy of $dbname..."
        /usr/bin/sqlite3 "$db" ".backup '$BACKUP_DIR/${dbname}_tmp'"
    fi
done

# 2. Package and compress all database copies
echo "Compressing backup files..."
cd "$BACKUP_DIR"
tar -cf "$BACKUP_TAR" *_tmp
rm -f "$BACKUP_DIR"/*_tmp
gzip -f "$BACKUP_TAR"
COMPRESSED_FILE="${BACKUP_TAR}.gz"

# 3. Upload to Google Drive folder using rclone
if command -v /usr/bin/rclone &> /dev/null; then
    echo "Uploading backup to Google Drive..."
    /usr/bin/rclone copy "$COMPRESSED_FILE" "${REMOTE_NAME}:/" || echo "rclone upload failed, local backup kept"
fi

# 4. Clean up local backups older than RETENTION_DAYS
find "$BACKUP_DIR" -name "*.db.gz" -mtime +$RETENTION_DAYS -delete
find "$BACKUP_DIR" -name "*.tar.gz" -mtime +$RETENTION_DAYS -delete

echo "=== Backup Completed Successfully: $(date) ==="
