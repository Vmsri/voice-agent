# Xelend Voice Agent Integration Setup

This guide walks you through setting up the Groq and Kaleyra integrations for the debt collection voice agent.

## Required Environment Variables

Create a `.env` file in the project root with the following variables:

```bash
# Groq API Configuration
GROQ_API_KEY=your_groq_api_key_here

# Google Cloud Text-to-Speech
GOOGLE_APPLICATION_CREDENTIALS=/Users/srikanthvms/projects/altur-vocode-main/google_credentials.json

# Kaleyra Telephony Configuration
KALEYRA_API_KEY=your_kaleyra_api_key
KALEYRA_API_SECRET=your_kaleyra_api_secret
KALEYRA_WEBHOOK_URL=https://your-domain.com
KALEYRA_WEBHOOK_SECRET=your_webhook_secret

# Optional: Redis for state management
REDIS_URL=redis://localhost:6379

# Optional: Sentry for error monitoring
SENTRY_DSN=your_sentry_dsn
```

## 1. Groq Setup

### Get API Key
1. Visit [Groq Console](https://console.groq.com/)
2. Create an account or sign in
3. Navigate to API Keys section
4. Create a new API key
5. Copy the key and set `GROQ_API_KEY` in your `.env` file

### Models Used
- **Transcription**: `whisper-large-v3-turbo` - Fast, accurate speech-to-text
- **LLM**: `llama-3.3-70b-versatile` - High-quality conversational AI

## 2. Google Cloud Text-to-Speech Setup

### Service Account Setup
1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select existing one
3. Enable the Text-to-Speech API
4. Create a service account:
   - Go to IAM & Admin > Service Accounts
   - Click "Create Service Account"
   - Give it a name like "vocode-tts"
   - Grant "Cloud Text-to-Speech User" role
5. Create and download JSON key file
6. Set `GOOGLE_APPLICATION_CREDENTIALS` to the path of this file

### Voice Configuration
The agent uses `en-US-Neural2-C` voice by default for professional, clear speech suitable for debt collection calls.

## 3. Kaleyra Telephony Setup

### Get API Credentials
1. Visit [Kaleyra Portal](https://portal.kaleyra.io/)
2. Create an account or sign in
3. Navigate to API section
4. Get your API Key and API Secret
5. Set up webhook endpoint for call events

### Webhook Configuration
Set up your webhook endpoint to receive call events:
- URL: `https://your-domain.com/webhooks/kaleyra`
- Events: call_started, call_answered, call_ended, dtmf
- Authentication: Use webhook secret for signature validation

### Audio Settings
Kaleyra is configured for:
- Sample Rate: 8kHz (phone quality)
- Encoding: μ-law (MULAW)
- Chunk Size: 160 bytes (20ms audio)

## 4. Testing the Integration

### Quick Test
```bash
# Start the development server
poetry run uvicorn demo_app:app --host 0.0.0.0 --port 8000 --reload

# Test integrations
curl http://localhost:8000/integration-test
```

### Debt Collection Call Test
```bash
# Start a test debt collection call
curl -X POST http://localhost:8000/start-debt-collection-call \
  -H "Content-Type: application/json" \
  -d '{
    "to_phone": "+1234567890",
    "from_phone": "+1987654321", 
    "account_info": {
      "name": "John Doe",
      "balance": "$1,250.00",
      "account_number": "12345"
    }
  }'
```

## 5. Production Deployment

### Docker Configuration
Build and run with environment variables:

```bash
# Build the image
docker build -t xelend-voice-agent .

# Run with environment file
docker run --env-file .env -p 8000:8000 xelend-voice-agent
```

### Environment Setup
```bash
# Install dependencies
poetry install

# Run debt collection agent
poetry run python debt_collection_agent.py
```

## 6. Compliance Configuration

### FDCPA Compliance Features
- ✅ Proper debt collection disclosures
- ✅ Call recording for quality assurance
- ✅ Respectful, professional language
- ✅ Time-of-day calling restrictions
- ✅ DNC (Do Not Call) handling
- ✅ Debt validation request handling

### Monitoring & Logging
- Call recordings stored securely
- Compliance scoring for each interaction
- Real-time monitoring dashboard
- FDCPA violation alerts

## 7. Troubleshooting

### Common Issues

**Groq API Errors**
- Check API key validity
- Verify rate limits not exceeded
- Ensure model names are correct

**Google TTS Issues**
- Verify service account permissions
- Check credentials file path
- Ensure Text-to-Speech API is enabled

**Kaleyra Connection Problems**
- Verify API credentials
- Check webhook URL accessibility
- Confirm audio format compatibility

### Debug Logs
Enable detailed logging:
```bash
export LOG_LEVEL=DEBUG
poetry run uvicorn demo_app:app --log-level debug
```

## 8. Scaling Considerations

### High Volume Deployment
- Use Redis cluster for state management
- Deploy multiple agent instances
- Configure load balancer for webhooks
- Monitor resource usage and latency

### Performance Optimization
- Groq provides sub-second response times
- Google TTS cached for common phrases
- Kaleyra global infrastructure for reliability
- Audio compression for bandwidth efficiency

## Support

For technical support or questions about the integration:
- Check the logs for detailed error messages
- Test each integration individually using the test endpoints
- Verify all environment variables are set correctly
- Ensure network connectivity to all APIs
