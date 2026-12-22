"""Synchronous desktop adapters for the same pipeline used by FastAPI."""

import asyncio


def call_sign_nmf_decode(
    gloss_sequence: list[str], nmf_features: dict[str, float], scene: str = "hospital"
) -> dict:
    from app import server

    return asyncio.run(
        server.api_sign_nmf_decode(
            server.UplinkDecodeRequest(gloss_sequence=gloss_sequence, nmf_features=nmf_features, scene=scene)
        )
    )


def call_downlink_pipeline(
    spoken_text: str, scene: str = "hospital", inject_adversarial: str | None = None, candidate=None
) -> dict:
    from app import server

    return asyncio.run(
        server.api_downlink_pipeline(
            server.DownlinkGlossRequest(
                spoken_text=spoken_text,
                scene=scene,
                inject_adversarial=inject_adversarial,
                candidate=candidate,
            )
        )
    )


def call_anti_hallucination(
    source_text: str, gloss_tokens: list[str], nmf_markers: list[str], scene: str = "hospital"
) -> dict:
    from app import server

    return asyncio.run(
        server.api_anti_hallucination(
            server.AntiHallucinationRequest(
                source_text=source_text, gloss_tokens=gloss_tokens, nmf_markers=nmf_markers, scene=scene
            )
        )
    )


def call_triage_policy(
    mode: str, user_input: str, pain_parts: list[str], pain_level: int, submitted_docs: list[str]
) -> dict:
    from app import server

    return asyncio.run(
        server.api_triage_policy(
            server.TriagePolicyRequest(
                mode=mode,
                user_input=user_input,
                pain_parts=pain_parts,
                pain_level=pain_level,
                submitted_docs=submitted_docs,
            )
        )
    )


def call_dialect_adapt(
    term_name: str, region_dialect: str, sample_count: int, gesture_description: str
) -> dict:
    from app import server

    return asyncio.run(
        server.api_dialect_adapt(
            server.DialectAdaptRequest(
                term_name=term_name,
                region_dialect=region_dialect,
                sample_count=sample_count,
                gesture_description=gesture_description,
            )
        )
    )


def call_privacy_pia(session_summary: str = "") -> dict:
    from app import server

    return asyncio.run(server.api_privacy_pia(server.PrivacyAuditRequest(session_summary=session_summary)))


def call_test_ollama(service_id: str) -> dict:
    from app import server

    return asyncio.run(server.api_test_ollama(service_id))
