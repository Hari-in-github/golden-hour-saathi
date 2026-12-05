from __future__ import annotations

from pydantic import BaseModel

from golden_hour_saathi.domain.models import LanguageCode, utc_now

NO_DEPOSIT_TEMPLATES: dict[LanguageCode, str] = {
    LanguageCode.TAMIL: (
        "கட்டணம் இல்லை (No deposit). PM-RAHAT திட்டத்தின் கீழ் 7 நாட்களுக்கு ₹1,50,000 வரை "
        "அவசர சிகிச்சை முற்றிலும் இலவசம். சிகிச்சை எண்: {tx_id}."
    ),
    LanguageCode.HINDI: (
        "कोई जमा राशि (deposit) नहीं देनी है। PM-RAHAT योजना के तहत 7 दिनों तक ₹1,50,000 तक का "
        "इमरजेंसी इलाज बिल्कुल मुफ्त है। केस आईडी: {tx_id}।"
    ),
    LanguageCode.HINGLISH: (
        "Koi deposit nahi dena hai. PM-RAHAT ke tahat 7 din aur ₹1,50,000 tak emergency ilaaj "
        "bilkul free hai. Case ID: {tx_id}."
    ),
    LanguageCode.BHOJPURI: (
        "कवनो जमा पईसा नइखे देवे के। PM-RAHAT से 7 दिन आ ₹1,50,000 ले इलाज एकदम फ्री बा। "
        "केस नंबर: {tx_id}।"
    ),
    LanguageCode.ENGLISH: (
        "No deposit is required. Emergency trauma treatment up to ₹1,50,000 for 7 days is free "
        "under PM-RAHAT. Treatment ID: {tx_id}."
    ),
}


class DispatchMessage(BaseModel):
    channel: str
    recipient: str
    language: LanguageCode
    text: str
    sent_at: str


class NotificationService:
    """Simulates WhatsApp / SMS / spoken family notifications with multilingual templates."""

    def format_no_deposit_notice(self, language: LanguageCode, tx_id: str) -> str:
        tpl = NO_DEPOSIT_TEMPLATES.get(language, NO_DEPOSIT_TEMPLATES[LanguageCode.ENGLISH])
        return tpl.format(tx_id=tx_id)

    def send_family_no_deposit_notice(
        self,
        recipient_phone: str,
        language: LanguageCode,
        tx_id: str,
    ) -> DispatchMessage:
        return DispatchMessage(
            channel="whatsapp_voice_and_sms",
            recipient=recipient_phone,
            language=language,
            text=self.format_no_deposit_notice(language, tx_id),
            sent_at=utc_now().isoformat(),
        )

    def send_hospital_pre_alert(self, hospital_phone: str, summary: str) -> DispatchMessage:
        return DispatchMessage(
            channel="hospital_emergency_desk_alert",
            recipient=hospital_phone,
            language=LanguageCode.ENGLISH,
            text=f"INCOMING GOLDEN-HOUR TRAUMA ALERT: {summary}. Prepare PM-RAHAT zero-deposit admission.",
            sent_at=utc_now().isoformat(),
        )
