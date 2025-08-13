import asyncio
import os
from typing import AsyncGenerator, Optional

from vocode.streaming.agent.groq_agent import GroqAgent
from vocode.streaming.models.agent import GroqAgentConfig
from vocode.streaming.models.message import BaseMessage
from vocode.streaming.models.synthesizer import GoogleSynthesizerConfig
from vocode.streaming.models.transcriber import TranscriberConfig
from vocode.streaming.synthesizer.google_synthesizer import GoogleSynthesizer
from vocode.streaming.telephony.conversation.kaleyra_phone_conversation import KaleyraPhoneConversation
from vocode.streaming.transcriber.groq_transcriber import GroqTranscriber, GroqTranscriberConfig
from vocode.streaming.models.telephony import KaleyraConfig
from loguru import logger


class DebtCollectionAgentConfig(GroqAgentConfig):
    """Configuration for debt collection agent with compliance features"""
    
    def __init__(self, **kwargs):
        # Debt collection specific prompt
        debt_collection_prompt = """You are a professional debt collection agent working for Xelend. Your role is to:

1. COMPLIANCE FIRST: Always follow FDCPA regulations
   - Start with proper identification and mini-Miranda warning
   - Provide full debt collection disclosure
   - Respect consumer rights and requests

2. PROFESSIONAL TONE: 
   - Be respectful, empathetic, and understanding
   - Avoid aggressive or threatening language
   - Use a calm, professional demeanor

3. CONVERSATION FLOW:
   - Verify debtor identity before discussing account details
   - Present account information clearly
   - Listen to customer concerns and objections
   - Offer payment solutions and arrangements
   - Document all promises and agreements

4. COMPLIANCE REQUIREMENTS:
   - Give proper disclosures: "This is an attempt to collect a debt and any information obtained will be used for that purpose"
   - Respect DNC requests immediately
   - Stop calling if consumer disputes debt and requests validation
   - Honor requests to communicate only in writing
   - Respect requests to call back at convenient times

5. PROHIBITED ACTIONS:
   - Never threaten legal action unless authorized and intended
   - Do not discuss the debt with unauthorized third parties
   - Never use obscene, profane, or abusive language
   - Do not make false or misleading statements
   - Do not harass or intimidate

6. PAYMENT PROCESSING:
   - Offer various payment options
   - Explain payment arrangements clearly
   - Confirm payment method and amount
   - Provide confirmation numbers
   - Schedule follow-up calls appropriately

Remember: Every interaction must be compliant, professional, and focused on resolution while respecting consumer rights."""

        super().__init__(
            prompt_preamble=debt_collection_prompt,
            model_name="llama-3.3-70b-versatile",
            temperature=0.3,  # Lower temperature for more consistent responses
            max_tokens=512,   # Reasonable response length
            use_backchannels=True,
            backchannel_probability=0.3,
            **kwargs
        )


class DebtCollectionAgent:
    """Complete debt collection voice agent with Groq and Kaleyra integration"""
    
    def __init__(
        self,
        groq_api_key: str,
        kaleyra_config: KaleyraConfig,
        google_credentials_path: Optional[str] = None,
    ):
        self.groq_api_key = groq_api_key
        self.kaleyra_config = kaleyra_config
        self.google_credentials_path = google_credentials_path
        
        # Set environment variables
        os.environ["GROQ_API_KEY"] = groq_api_key
        if google_credentials_path:
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = google_credentials_path
        
        logger.info("Debt collection agent initialized")

    def create_transcriber_config(self) -> GroqTranscriberConfig:
        """Create Groq transcriber configuration for phone calls"""
        return GroqTranscriberConfig(
            sampling_rate=8000,  # Phone quality
            audio_encoding="mulaw",
            chunk_size=160,
            model="whisper-large-v3-turbo",
            api_key=self.groq_api_key,
            language="en",
            response_format="verbose_json",
            temperature=0.0,  # Deterministic transcription
        )

    def create_agent_config(self, account_info: dict = None) -> DebtCollectionAgentConfig:
        """Create debt collection agent configuration"""
        
        # Customize initial message based on account info
        if account_info:
            initial_message = f"Hello, may I speak with {account_info.get('name', '[Customer Name]')}? This is calling from Xelend regarding your account."
        else:
            initial_message = "Hello, this is calling from Xelend regarding your account. May I please speak with the account holder?"
        
        return DebtCollectionAgentConfig(
            groq_api_key=self.groq_api_key,
            initial_message=BaseMessage(text=initial_message),
        )

    def create_synthesizer_config(self) -> GoogleSynthesizerConfig:
        """Create Google TTS configuration for natural voice"""
        return GoogleSynthesizerConfig(
            sampling_rate=8000,
            audio_encoding="mulaw",
            voice_name="en-US-Neural2-C",  # Professional female voice
            pitch=0.0,
            speaking_rate=0.9,  # Slightly slower for clarity
        )

    async def start_debt_collection_call(
        self, 
        to_phone: str, 
        from_phone: str,
        account_info: dict = None,
        conversation_id: Optional[str] = None
    ) -> KaleyraPhoneConversation:
        """Start a debt collection call"""
        
        try:
            # Create configurations
            transcriber_config = self.create_transcriber_config()
            agent_config = self.create_agent_config(account_info)
            synthesizer_config = self.create_synthesizer_config()
            
            # Create conversation
            conversation = KaleyraPhoneConversation(
                direction="outbound",
                from_phone=from_phone,
                to_phone=to_phone,
                kaleyra_config=self.kaleyra_config,
                conversation_id=conversation_id,
                transcriber_config=transcriber_config,
                agent_config=agent_config,
                synthesizer_config=synthesizer_config,
            )
            
            # Start the outbound call
            call_id = await conversation.start_outbound_call()
            logger.info(f"Debt collection call started: {call_id} to {to_phone}")
            
            return conversation
            
        except Exception as e:
            logger.error(f"Failed to start debt collection call: {e}")
            raise

    async def handle_inbound_call(
        self,
        from_phone: str,
        to_phone: str,
        call_id: str,
        account_info: dict = None
    ) -> KaleyraPhoneConversation:
        """Handle incoming debt collection call"""
        
        try:
            # Create configurations
            transcriber_config = self.create_transcriber_config()
            agent_config = self.create_agent_config(account_info)
            synthesizer_config = self.create_synthesizer_config()
            
            # Create conversation for inbound call
            conversation = KaleyraPhoneConversation(
                direction="inbound",
                from_phone=from_phone,
                to_phone=to_phone,
                kaleyra_config=self.kaleyra_config,
                conversation_id=f"inbound-{call_id}",
                transcriber_config=transcriber_config,
                agent_config=agent_config,
                synthesizer_config=synthesizer_config,
            )
            
            # Set the call ID
            conversation.call_id = call_id
            
            logger.info(f"Handling inbound debt collection call: {call_id} from {from_phone}")
            
            return conversation
            
        except Exception as e:
            logger.error(f"Failed to handle inbound call: {e}")
            raise

    def create_compliance_monitor(self):
        """Create compliance monitoring for FDCPA adherence"""
        return {
            "required_disclosures": [
                "This is an attempt to collect a debt",
                "Any information obtained will be used for that purpose"
            ],
            "prohibited_phrases": [
                "lawsuit", "garnish", "arrest", "jail", "prison"
            ],
            "time_restrictions": {
                "start_time": "08:00",
                "end_time": "21:00", 
                "timezone": "local"
            },
            "frequency_limits": {
                "max_calls_per_day": 3,
                "max_calls_per_week": 7
            }
        }


# Example usage and configuration
if __name__ == "__main__":
    # Example configuration
    kaleyra_config = KaleyraConfig(
        api_key=os.getenv("KALEYRA_API_KEY"),
        api_secret=os.getenv("KALEYRA_API_SECRET"),
        webhook_url=os.getenv("KALEYRA_WEBHOOK_URL"),
        webhook_secret=os.getenv("KALEYRA_WEBHOOK_SECRET"),
        record=True,  # Enable call recording for compliance
    )
    
    # Initialize debt collection agent
    debt_agent = DebtCollectionAgent(
        groq_api_key=os.getenv("GROQ_API_KEY"),
        kaleyra_config=kaleyra_config,
        google_credentials_path=os.getenv("GOOGLE_APPLICATION_CREDENTIALS"),
    )
    
    # Example: Start outbound collection call
    async def example_outbound_call():
        account_info = {
            "name": "John Doe",
            "account_number": "12345",
            "balance": "$1,250.00",
            "last_payment": "2024-01-15"
        }
        
        conversation = await debt_agent.start_debt_collection_call(
            to_phone="+1234567890",
            from_phone="+1987654321",
            account_info=account_info
        )
        
        # Monitor the conversation
        while conversation.is_active():
            await asyncio.sleep(1)
        
        logger.info("Call completed")
    
    # Run the example
    # asyncio.run(example_outbound_call())
