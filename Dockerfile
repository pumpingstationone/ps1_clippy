FROM python:3.12-slim

WORKDIR /app

# Install uv for fast dependency management
RUN pip install uv

# Copy project files
COPY pyproject.toml .
COPY ps1_clippy/ ps1_clippy/
COPY flows/ flows/

# Install dependencies
RUN uv pip install --system -e .

# Run the bot
CMD ["python", "-m", "ps1_clippy"]
