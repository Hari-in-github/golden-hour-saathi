from __future__ import annotations

from golden_hour_saathi.kb.retriever import get_retriever


def test_kb_returns_cited_passages() -> None:
    retriever = get_retriever()

    hits_deposit = retriever.search("hospital asking deposit PM-RAHAT free treatment")
    assert hits_deposit
    assert "PM-RAHAT" in hits_deposit[0].entry.citation
    assert "1,50,000" in hits_deposit[0].entry.content

    hits_bleeding = retriever.search("khoon beh raha hai bleeding first aid", category="first_aid")
    assert hits_bleeding
    assert "First-Aid" in hits_bleeding[0].entry.citation

    hits_gs = retriever.search("police fear witness good samaritan 25000 reward", category="good_samaritan")
    assert len(hits_gs) >= 1
    assert all(h.entry.citation for h in hits_gs)

    hits_hr = retriever.search("hit and run compensation 2 lakh", category="compensation")
    assert hits_hr
    assert "Hit-and-Run" in hits_hr[0].entry.citation
