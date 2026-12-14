"""Code shared by both browser engines."""

# Bing gives 3 points per search in India, capped at 60 per day, so 20 searches
# exhaust the daily search points. Extra searches cannot earn anything.
MAX_SEARCHES = 20
