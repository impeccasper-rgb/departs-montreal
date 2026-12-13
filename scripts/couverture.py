"""Mesure « toutes les aubaines » : ce qu'on voit et ce qu'on manque. Module pur (aucun réseau).

Deux mesures, publiées dans couverture.json à chaque passage :
  1. couverture des fenêtres : pour chaque fenêtre de priorité 1 qui commence dans les 120 jours (Fêtes, relâche, Pâques), combien de
     destinations soleil ont au moins un prix récent logé dans la fenêtre (billet du cache de moins de 7 jours ou offre affichée) ;
  2. capture des annonces humaines : parmi les annonces des publicateurs (Secret Flying, Flytrippers…) dont on lit la destination et le prix en
     dollars, combien ont chez nous une offre au moins aussi bonne (à 15 % près). Les manques sont listés : c'est la liste de travail.
"""
import datetime
import re
import fenetres as F
import balayage as B

TOLERANCE = 1.15
HIST_JOURS = 30           # historique de la couverture : une valeur par jour, 30 jours au plus


def historique(prev, today, fens):
    """hist = {« AAAA-MM-JJ » : {id de fenêtre : destinations couvertes}} : une valeur par jour (celle du dernier passage), 30 jours au plus.
    Relit l'historique du couverture.json précédent (absent, mal formé ou sans `hist` : on repart de zéro) ; ignore dates invalides, futures ou trop anciennes
    et valeurs qui ne sont pas des entiers positifs ou nuls."""
    h = {}
    old = prev.get('hist') if isinstance(prev, dict) else None
    if isinstance(old, dict):
        debut = (today - datetime.timedelta(days=HIST_JOURS - 1)).isoformat()
        for j, v in old.items():
            if isinstance(j, str) and re.match(r'^\d{4}-\d{2}-\d{2}$', j) and debut <= j <= today.isoformat() and isinstance(v, dict):
                h[j] = {k: n for k, n in v.items() if isinstance(k, str) and isinstance(n, int) and not isinstance(n, bool) and n >= 0}
    h[today.isoformat()] = {f['id']: f['couvertes'] for f in fens}
    for j in sorted(h)[:-HIST_JOURS]:
        del h[j]
    return h


def mesurer(now, deals, latest_items, vl, prev=None):
    today = now.date()
    cov = B.couverts(latest_items, today)
    for d in deals:
        if d.get('destination') in F.SOLEIL:
            w = F.fenetre_de(d.get('date_start'), d.get('date_end'))
            if w:
                cov.setdefault(w['id'], set()).add(d['destination'])
    fens = []
    for w in F.fenetres(today, 120):
        if w['prio'] != 1:
            continue
        ok = cov.get(w['id'], set()) & set(F.SOLEIL_A)
        manq = sorted(set(F.SOLEIL_A) - ok)
        fens.append({'id': w['id'], 'label': w['label'], 'du': w['start'].isoformat(), 'au': w['end'].isoformat(), 'visees': len(F.SOLEIL_A),
                     'couvertes': len(ok), 'pct': round(100 * len(ok) / len(F.SOLEIL_A)), 'manquantes': manq})
    mine = {}
    for d in deals:
        p = d.get('price_cad')
        if p and d.get('destination') and (d.get('trip_type') or 'aller-retour') == 'aller-retour':
            mine[d['destination']] = min(p, mine.get(d['destination'], 1e9))
    comp = cap = 0
    manques = []
    for x in vl:
        if not x.get('prix') or not x.get('codes') or x.get('as'):
            continue
        comp += 1
        propres = [mine[c] for c in x['codes'] if c in mine]
        mp = min(propres) if propres else None
        if mp is not None and mp <= x['prix'] * TOLERANCE:
            cap += 1
        else:
            manques.append({'source': x.get('src'), 'titre': x.get('titre'), 'lien': x.get('lien'), 'destination': x['codes'], 'prix_annonce': x['prix'], 'notre_prix': mp})
    src = {}
    for d in deals:
        k = str(d.get('source_name') or 'autre').split(' (')[0]
        src[k] = src.get(k, 0) + 1
    return {'updated': now.isoformat(),
            'note': ("Couverture : destinations soleil avec au moins un prix récent logé dans la fenêtre. Capture : annonces des publicateurs d'aubaines "
                     "(destination et prix lus dans le titre) pour lesquelles le site montre une offre au moins aussi bonne, à 15 % près."),
            'fenetres': fens, 'hist': historique(prev, today, fens),
            'annonces': {'comparables': comp, 'captees': cap, 'taux': round(100 * cap / comp) if comp else None, 'manques': manques[:15]},
            'sources': src, 'offres': len(deals)}
