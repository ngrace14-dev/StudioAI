# Easy Home Laptop + Cloud Computer Guide

Your home Dell laptop is the **remote control**.
A rented cloud computer (called a **pod**) does the heavy 3D and art work so your laptop stays fast and cool.

---

## Part 1: Install & Set Up Ollama on Your Home Laptop (Only Do This One Time)

* Turn on your Dell laptop and connect to Wi-Fi.
* Check if Ollama is already installed:
  * Click the **Start** menu, type **PowerShell**, and open it.
  * Type `ollama --version` and press **Enter**.
  * If you see a version number, Ollama is already installed—skip to pulling the brain below!
* **If Ollama was deleted or is not installed:**
  * **Easy Website Way:**
    * Open your web browser and go to `https://ollama.com/download`.
    * Click **Download for Windows**.
    * Open the downloaded `OllamaSetup.exe` file and click **Install**.
    * Wait for the little llama icon to show up in the bottom-right corner of your Windows taskbar (near the clock).
  * **OR Fast PowerShell Way:**
    * Type this in PowerShell and press **Enter**:
      ```powershell
      winget install Ollama.Ollama
      ```
    * Close PowerShell and open a brand-new PowerShell window so Windows knows the `ollama` command.
* Allow your web page to talk to Ollama (only needed once):
  ```powershell
  setx OLLAMA_ORIGINS "*"
  ```
* Download the small, fast helper brain (`qwen2.5:3b`):
  ```powershell
  ollama pull qwen2.5:3b
  ```
* Wait for the download bar to reach 100%.
* Type these two commands to go into your project folder and build your custom **Studio Architect** helper:
  ```powershell
  cd StudioAI
  ollama create studio-architect -f guardrails/Modelfile.studio
  ```
* You are done with Part 1! You do not have to repeat this part again.

---

## Part 2: Rent a Fast Computer Online (Only When You Want to Make Art or 3D)

* Go to **RunPod** or **Vast.ai** in your web browser.
* Pick a cheap **RTX 3090** or **RTX 4090** computer (about 15 to 35 cents per hour).
* Pick a template that has **ComfyUI** and open ports **8188** and **8080**.
* Start the rented computer and open its terminal window.
* Start the **Picture Maker** (ComfyUI) with this command:
  ```bash
  python main.py --listen 0.0.0.0 --port 8188 --enable-cors-header
  ```
* Open a second terminal on the rented computer and start the **3D Maker** (Hunyuan3D-2):
  ```bash
  python api_server.py --host 0.0.0.0 --port 8080 --enable_tex
  ```
* Copy the two web links (URLs) that RunPod or Vast.ai gives you for port **8188** and port **8080**.

---

## Part 3: Turn On StudioAI on Your Laptop

* On your Dell laptop, open **PowerShell** inside the `StudioAI` folder.
* Paste this command, using your two copied links, and press **Enter**:
  ```powershell
  python scripts/launcher.py --comfyui-url YOUR_8188_LINK --mesh3d-url YOUR_8080_LINK
  ```
* Wait a few seconds. Your web browser will open automatically!
* You will see 4 colored dots at the top of the page (**Gateway**, **Ollama**, **ComfyUI**, **3D Mesh**). Green dots mean that part is awake and ready.
* Click the **Guardrail Architect (From Zero)** tab to set your own rules (what words to allow or block, and how your characters should look).
* Click **Save Guardrails to Gateway**.
* Go back to **Prompt Sandbox & 3D Studio**, type what you want (like a character in a deep-V dress), and click:
  1. **Preview Guardrails** (check your rules first)
  2. **Generate Concept (.PNG)** (make the picture)
  3. **Generate 3D Mesh (.GLB)** (turn the picture into a 3D model you can spin around and download)

---

## Part 4: Turn Everything Off So You Stop Paying

* Click inside your laptop's PowerShell window and press **Ctrl + C** to turn off StudioAI.
* Go back to **RunPod** or **Vast.ai** in your browser.
* Click **Stop** or **Terminate** on your rented computer right away so it stops charging you money.

