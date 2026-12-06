import os
import sys

# The app lives in app/; put it on the path so tests can import main and the engines.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
