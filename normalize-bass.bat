@echo off
rem Starts Claude on the bass normalize brief (docs\briefs\bass-normalize.md).
cd /d "%~dp0"
git pull --ff-only
claude --dangerously-skip-permissions "Read docs/briefs/bass-normalize.md and run it start to finish. The B1X FOUR is my friend's pedal. I will record the 1 minute take when you are ready for it."
