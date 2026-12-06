"""Edge driver discovery and download."""
import logging
import os
import re
import shutil
import subprocess
import urllib.request
import zipfile

EDGE_DRIVER_BASE_URL = "https://msedgedriver.microsoft.com"

# --- Driver Management ---
def get_edge_version(binary_path=None):
	"""Gets the installed Edge browser version."""
	try:
		if os.name == 'nt':  # Windows - use registry
			cmd = ["cmd", "/c", "reg query", "HKEY_CURRENT_USER\\Software\\Microsoft\\Edge\\BLBeacon", "/v", "version"]
			result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
			if result.returncode == 0:
				for line in result.stdout.splitlines():
					match = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
					if match:
						return match.group(1)
		else:  # Linux
			cmd = ["microsoft-edge-stable", "--version"]
			result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
			if result.returncode == 0:
				match = re.search(r"(\d+\.\d+\.\d+\.\d+)", result.stdout)
				if match:
					return match.group(1)
	except Exception as e:
		logging.error(f"Failed to get Edge version: {e}")
	return None

def get_local_driver_version(driver_path):
	"""Gets the version of the locally installed msedgedriver."""
	try:
		result = subprocess.run([driver_path, "--version"], capture_output=True, text=True, timeout=10)
		if result.returncode == 0:
			match = re.search(r"(\d+\.\d+\.\d+\.\d+)", result.stdout)
			if match:
				return match.group(1)
	except Exception as e:
		logging.debug(f"Failed to get local driver version: {e}")
	return None

def download_edge_driver(version, target_driver_path):
	"""Downloads and installs the Edge driver for the given version to the target path."""
	try:
		driver_name = "msedgedriver.exe" if os.name == 'nt' else "msedgedriver"
		temp_dir = os.path.join(os.path.expanduser("~"), ".tmp_edge_driver")
		os.makedirs(temp_dir, exist_ok=True)
		
		if os.name == 'nt':  # Windows
			zip_name = "edgedriver_win64.zip"
		else:  # Linux
			zip_name = "edgedriver_linux64.zip"
		
		download_url = f"{EDGE_DRIVER_BASE_URL}/{version}/{zip_name}"
		zip_path = os.path.join(temp_dir, zip_name)
		
		logging.info(f"Downloading Edge driver from: {download_url}")
		urllib.request.urlretrieve(download_url, zip_path)
		logging.info(f"Downloaded to: {zip_path}")
		
		# Extract the zip
		logging.info("Extracting driver...")
		with zipfile.ZipFile(zip_path, 'r') as zip_ref:
			zip_ref.extractall(temp_dir)
		
		# Clean up zip file
		os.remove(zip_path)
		
		# Find the driver executable
		source_path = None
		for root, dirs, files in os.walk(temp_dir):
			if driver_name in files:
				source_path = os.path.join(root, driver_name)
				break
		
		if not source_path:
			logging.error("Driver executable not found after extraction")
			return None
		
		# Ensure target directory exists
		target_dir = os.path.dirname(target_driver_path)
		if target_dir and not os.path.exists(target_dir):
			os.makedirs(target_dir, exist_ok=True)
		
		# Remove existing driver if present
		if os.path.exists(target_driver_path):
			os.remove(target_driver_path)
		
		# Move to target
		shutil.move(source_path, target_driver_path)
		logging.info(f"Driver moved to: {target_driver_path}")
		
		# Clean up temp directory
		try:
			shutil.rmtree(temp_dir)
		except Exception:
			pass
		
		return target_driver_path
		
	except Exception as e:
		logging.error(f"Failed to download driver: {e}")
		return None

def ensure_edge_driver(binary_path=None, driver_path=None):
	"""Ensures we have the correct Edge driver version. Returns the driver path."""
	# Get the Edge version
	edge_version = get_edge_version(binary_path)
	if not edge_version:
		logging.warning("Could not determine Edge version")
		return None
	
	logging.info(f"Edge browser version: {edge_version}")
	
	# Check if user has a driver path configured and if it matches
	if driver_path and os.path.exists(driver_path):
		local_version = get_local_driver_version(driver_path)
		if local_version:
			logging.info(f"Local driver version: {local_version}")
			if local_version == edge_version:
				logging.info("Local driver version matches Edge version")
				return driver_path
			else:
				logging.info(f"Version mismatch. Updating driver from {local_version} to {edge_version}")
		else:
			logging.warning("Could not determine local driver version, downloading fresh")
	
	# Download the correct version
	logging.info(f"Downloading Edge driver version {edge_version}...")
	return download_edge_driver(edge_version, driver_path)
