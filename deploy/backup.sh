#!/bin/bash
set -e

# Configuration
DB_PATH="/app/crm-backend/crm.db"
BACKUP_DIR="/app/crm-backend/backups"
REMOTE_NAME="gdrive"
RETENTION_DAYS=7

# Ensure backup directory exists
mkdir -p "$BACKUP_DIR"

# Generate backup filename with timestamp
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="$BACKUP_DIR/crm_backup_$TIMESTAMP.db"

echo "=== Starting Backup: $(date) ==="

# 1. Perform SQLite hot backup
echo "Creating hot copy of the SQLite database..."
/usr/bin/sqlite3 "$DB_PATH" ".backup '$BACKUP_FILE'"

# 2. Compress the backup file
echo "Compressing backup file..."
gzip -f "$BACKUP_FILE"
COMPRESSED_FILE="${BACKUP_FILE}.gz"

# 3. Upload to Google Drive folder using rclone
echo "Uploading backup to Google Drive..."
/usr/bin/rclone copy "$COMPRESSED_FILE" "${REMOTE_NAME}:/"

# 4. Clean up local backups older than RETENTION_DAYS
echo "Cleaning up local backups older than $RETENTION_DAYS days..."
find "$BACKUP_DIR" -name "crm_backup_*.db.gz" -mtime +$RETENTION_DAYS -delete

echo "=== Backup Completed Successfully: $(date) ==="
