import os
import re
import json

def scan_file(filepath, keywords):
    matches = []
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            for i, line in enumerate(f, 1):
                for kw in keywords:
                    if kw.lower() in line.lower():
                        matches.append((i, line.strip()))
                        break
    except Exception as e:
        pass
    return matches

def scan_directory(directory, extensions, keywords):
    results = {}
    for root, _, files in os.walk(directory):
        if 'node_modules' in root or 'venv' in root or '.git' in root or 'dist' in root:
            continue
        for file in files:
            if any(file.endswith(ext) for ext in extensions):
                path = os.path.join(root, file)
                matches = scan_file(path, keywords)
                if matches:
                    results[path] = matches
    return results

if __name__ == "__main__":
    base_dir = r"C:\Users\gokul\Downloads\projects\jarvis_v3_complete\nexora_os"
    
    frontend_keywords = ['fake', 'mock', 'placeholder', 'console.log', 'todo', 'fixme', 'static data']
    backend_keywords = ['fake', 'mock', 'placeholder', 'pass', 'return none', 'todo', 'fixme', 'notimplemented']
    
    front_results = scan_directory(os.path.join(base_dir, "frontend"), ['.ts', '.tsx'], frontend_keywords)
    back_results = scan_directory(os.path.join(base_dir, "backend"), ['.py'], backend_keywords)
    
    with open("audit_results.json", "w") as f:
        json.dump({"frontend": front_results, "backend": back_results}, f, indent=2)
    print(f"Audit completed. Found {len(front_results)} frontend files and {len(back_results)} backend files with potential issues.")
