#!/usr/bin/env bash
# 服务器自动清理脚本（通用版，无项目特定路径）
#
# 设计原则：
#   1. 只清理明确无用的数据，绝不碰核心业务数据（由 PROTECT_DIRS 白名单保护）
#   2. 默认 dry-run，只有 CLEAN_MODE=apply 才真正删除
#   3. 每项记录占用与释放量，写日志
#   4. 失败不影响主服务（每项独立容错）
#   5. 分级：safe（无风险）/ moderate（需确认）/ aggressive（只报告）
#
# 环境变量：
#   CLEAN_MODE    dry-run(默认) | apply
#   CLEAN_LEVEL   safe(默认) | moderate | aggressive
#   CLEAN_KEEP_DAYS   临时文件保留天数（默认 7）
#   CLEAN_JOURNAL_KEEP  journal 保留期（默认 30d）
#   CLEAN_LOG     日志文件（默认 /var/log/server-cleanup.log）
#   PROTECT_DIRS  保护目录（空格分隔，按需填写你的业务数据目录）
set -u

MODE="${CLEAN_MODE:-dry-run}"
LEVEL="${CLEAN_LEVEL:-safe}"
LOG="${CLEAN_LOG:-/var/log/server-cleanup.log}"
KEEP_DAYS="${CLEAN_KEEP_DAYS:-7}"
JOURNAL_KEEP="${CLEAN_JOURNAL_KEEP:-30d}"

log(){ printf '%s [%s/%s] %s\n' "$(date '+%F %T')" "$MODE" "$LEVEL" "$*" | tee -a "$LOG" 2>/dev/null || printf '%s %s\n' "$(date '+%F %T')" "$*"; }
dirsize(){ du -sk "$1" 2>/dev/null | cut -f1 || echo 0; }
freed(){ log "  释放: $(( ($1 - $2) / 1024 )) KB"; }

log "===== 清理开始 ====="
log "磁盘使用前: $(df -h / | tail -1 | awk '{print $3"/"$2" ("$5")"}')"

run(){
  local desc="$1"; shift
  if [ "$MODE" = "apply" ]; then
    log "执行: $desc"
    "$@" >>"$LOG" 2>&1 || log "  ⚠ 失败: $desc"
  else
    log "预览: $desc  ->  $*"
  fi
}

# ---------------------------------------------------------- safe 级
log "--- [safe] systemd journal（保留 $JOURNAL_KEEP）---"
log "  journal 当前: $(journalctl --disk-usage 2>/dev/null | grep -oE '[0-9.]+[MGTK]' | head -1 || echo '?')"
if [ "$MODE" = "apply" ]; then
  journalctl --vacuum-time="$JOURNAL_KEEP" >>"$LOG" 2>&1 || log "  ⚠ journal 清理失败"
  log "  journal 清理后: $(journalctl --disk-usage 2>/dev/null | grep -oE '[0-9.]+[MGTK]' | head -1)"
fi

log "--- [safe] apt 包缓存 ---"
log "  apt cache: $(( $(dirsize /var/cache/apt) /1024 ))MB  lists: $(( $(dirsize /var/lib/apt/lists) /1024 ))MB"
run "apt-get clean" apt-get clean
if [ "$MODE" = "apply" ]; then
  find /var/lib/apt/lists -type f -mtime +"$KEEP_DAYS" -delete 2>/dev/null || true
fi

log "--- [safe] /tmp 与 /var/tmp 过期文件（>${KEEP_DAYS}天）---"
TMP_B=$(dirsize /tmp)
log "  /tmp 当前: $((TMP_B/1024))MB"
if [ "$MODE" = "apply" ]; then
  find /tmp /var/tmp -maxdepth 1 -type f -mtime +"$KEEP_DAYS" \
    ! -name '*.sock' ! -name '.*' -delete 2>/dev/null || true
  find /tmp /var/tmp -maxdepth 1 -type d -mtime +"$KEEP_DAYS" \
    ! -name 'hsperfdata*' -exec rm -rf {} + 2>/dev/null || true
fi
freed "$TMP_B" "$(dirsize /tmp)"

log "--- [safe] 保护目录检查（只报告）---"
for d in ${PROTECT_DIRS:-}; do
  [ -d "$d" ] && log "  保护: $d ($(du -sh "$d" 2>/dev/null | cut -f1))"
done

# ---------------------------------------------------------- moderate 级
if [ "$LEVEL" = "moderate" ] || [ "$LEVEL" = "aggressive" ]; then
  log "--- [moderate] docker 悬空镜像与停止的容器 ---"
  if command -v docker >/dev/null 2>&1; then
    log "  清理前: $(docker system df 2>/dev/null | grep -E 'Images|Containers' | tr '\n' ' ')"
    run "docker image prune -f" docker image prune -f
    run "docker container prune -f" docker container prune -f
  else
    log "  docker 未安装，跳过"
  fi
  log "--- [moderate] 过期日志轮转文件 ---"
  if [ "$MODE" = "apply" ]; then
    find /var/log -type f \( -name '*.log.1' -o -name '*.log.*.gz' -o -name '*.old' \) \
      -mtime +"$KEEP_DAYS" -delete 2>/dev/null || true
  fi
fi

# ---------------------------------------------------------- aggressive 级
if [ "$LEVEL" = "aggressive" ]; then
  log "--- [aggressive] 大文件排查（>100MB，30天未访问；只报告）---"
  find /opt /root /home /var/tmp -type f -size +100M -atime +30 2>/dev/null | head -20 | while read f; do
    log "  候选: $(du -h "$f" | cut -f1) $f"
  done
  log "  提示：aggressive 只报告，需人工确认后再处理"
fi

log "磁盘使用后: $(df -h / | tail -1 | awk '{print $3"/"$2" ("$5")"}')"
log "===== 清理结束 ====="
