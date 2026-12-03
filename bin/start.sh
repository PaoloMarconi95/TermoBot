#!/bin/bash

# Inizializza Conda (necessario fuori da shell interattiva)
source ~/miniforge3/etc/profile.d/conda.sh

# Attiva ambiente
conda activate termobotEnv

# Cartella del progetto (quella sopra bin/)
cd "$(dirname "$0")/.." || exit 1

# 1 worker (stato e lock Bluetooth in memoria), più thread così il polling
# non resta bloccato mentre il bot sta premendo. Timeout alto per il BLE.
exec gunicorn -k gthread -w 1 --threads 4 --timeout 120 -b 127.0.0.1:8001 app:app
