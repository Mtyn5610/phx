# Restricted Python execution (step 7)

Build the local image explicitly: `docker build -t phoenix-sandbox:local sandbox`.
The client refuses to execute if Docker/the image is unavailable. It never uses
host Python, mounts host files, pulls an image on demand, or enables container networking.
Use a trusted dedicated machine/VM and review the Docker runtime configuration.
Container isolation does not defend against all kernel or runtime vulnerabilities.
The helper limits input, collected output, memory, processes, CPU and runtime.
Only Python is supported; other languages need reviewed container images and runner implementations.
Do not pass private credentials or sensitive source files to untrusted code.
