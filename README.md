# MyEnedis

Intégration Home Assistant pour suivre la consommation et la production
d'un compteur Linky, par l'intermédiaire de la passerelle MyElectricalData.
Elle fournit ses capteurs, des compteurs pour le tableau Énergie et sa
propre carte, sans service ni conteneur supplémentaire à faire tourner.

<p align="center">
  <img src="img/carte-sombre.png" alt="Carte MyEnedis, thème sombre" width="420">
  <img src="img/carte-claire.png" alt="Carte MyEnedis, thème clair" width="420">
</p>

Les captures de cette page utilisent des données d'exemple.

## Sommaire

- [Ce que fait l'intégration](#ce-que-fait-lintégration)
- [Origine du projet](#origine-du-projet)
- [Avant de commencer](#avant-de-commencer)
- [Installation](#installation)
- [Configuration](#configuration)
- [La carte](#la-carte)
- [Tableau Énergie](#tableau-énergie)
- [Capteurs](#capteurs)
- [Fonctionnement et quotas](#fonctionnement-et-quotas)
- [En cas de problème](#en-cas-de-problème)
- [Limites connues](#limites-connues)
- [Historique des versions](#historique-des-versions)

## Ce que fait l'intégration

- Connexion à la passerelle **MyElectricalData V2**
  (www.v2.myelectricaldata.fr) avec le couple `client_id` / `client_secret`.
- Consommation de la veille, des sept derniers jours, de la semaine, du mois
  et de l'année, avec les comparaisons aux périodes précédentes.
- Coûts calculés avec vos prix, en tarif de base ou en heures pleines et
  creuses.
- Production, pour les installations qui injectent sur le réseau.
- Signal EcoWatt et couleurs Tempo.
- Trois capteurs conçus pour le tableau Énergie de Home Assistant, qui
  évitent de ressaisir le prix du kWh.
- Une carte Lovelace livrée avec l'intégration, dont chaque bloc s'active
  ou se masque depuis un éditeur visuel.
- Un formulaire de configuration en plusieurs écrans, qui vérifie les
  identifiants avant d'enregistrer.

L'intégration tient compte du rythme de publication d'Enedis. Les données
d'une journée n'arrivent que le lendemain : en attendant, les capteurs
gardent leur dernière valeur connue au lieu de retomber à zéro, et la carte
indique la journée réellement affichée.

## Origine du projet

Ce dépôt est un fork de [saniho/apiEnedis](https://github.com/saniho/apiEnedis).
Le socle (récupération des données, calculs, gestion des heures creuses,
historique) est le travail de saniho et des contributeurs du projet
d'origine. Ce fork n'est pas une version officielle et n'est pas maintenu
par eux.

Il est né du passage de la passerelle MyElectricalData en version 2, que
l'intégration d'origine ne gère pas, et s'en est éloigné depuis.

| | Projet d'origine | Ce fork |
| --- | --- | --- |
| Passerelle MyElectricalData V2 | non | oui |
| Domaine et dossier | `myEnedis` / `apiEnedis` | `myenedis` / `myenedis` |
| Installation par lien GitHub | non | oui |
| Configuration | un écran, jeton unique | plusieurs écrans, identifiants vérifiés |
| Carte | projet séparé | livrée avec l'intégration |
| Capteurs pour le tableau Énergie | cumul annuel, détail horaire | compteurs dédiés |
| Donnée du jour pas encore publiée | capteurs à zéro | dernière valeur conservée |

Une installation du projet d'origine est reprise automatiquement, capteurs
et historique compris. Voir [Installation](#installation).

## Avant de commencer

- Créez un compte sur www.v2.myelectricaldata.fr et donnez votre
  consentement Enedis pour votre point de livraison.
- Dans votre [espace client Enedis](https://mon-compte-client.enedis.fr/),
  activez l'enregistrement et la collecte de la consommation horaire.
- Relevez votre `Client ID` et votre `Client Secret` dans Paramètres > API
  de votre compte MyElectricalData. Le secret n'est affiché qu'une fois à
  sa création.
- Munissez-vous de votre numéro de PDL (14 chiffres, présent sur la facture).

Sur un compte MyElectricalData tout juste créé, la passerelle ne possède
que les derniers jours. Elle charge le reste de l'historique petit à petit.
Les totaux du mois et de l'année sont donc incomplets pendant quelques
jours, ce que la carte signale.

## Installation

### Par lien GitHub ou avec HACS

Ajoutez le dépôt `https://github.com/lyes-belhadj/myenedis` comme dépôt
personnalisé de type « Intégration », installez puis redémarrez Home
Assistant.

### Manuellement

1. Téléchargez l'archive `myenedis.zip` de la
   [dernière release](https://github.com/lyes-belhadj/myenedis/releases/latest).
2. Décompressez-la dans un dossier `custom_components/myenedis` de votre
   configuration Home Assistant.
3. Redémarrez Home Assistant.

### Vous utilisiez une version 2.x ou le projet d'origine

Depuis la version 3.0.0, le dossier s'appelle `myenedis` et non plus
`apiEnedis`, et le domaine est `myenedis` au lieu de `myEnedis`. Home
Assistant ne sait pas renommer une intégration, la reprise se fait donc
ainsi.

1. Faites une sauvegarde de Home Assistant.
2. Installez cette version comme indiqué ci-dessus, sans supprimer
   l'ancienne entrée de l'intégration.
3. Redémarrez, puis allez dans Paramètres > Appareils et services >
   Ajouter une intégration et cherchez `MyEnedis`.
4. Un écran propose de reprendre la configuration existante. Validez.
5. Supprimez ensuite le dossier `custom_components/apiEnedis` et, si vous
   l'aviez installé par HACS, retirez l'ancien dépôt de HACS.

Les capteurs gardent leurs identifiants, leurs réglages et leur historique.
L'ancienne entrée est supprimée automatiquement. Les cartes et les
automatisations n'ont pas à être modifiées.

## Configuration

Allez dans Paramètres > Appareils et services > Ajouter une intégration,
puis cherchez `MyEnedis`.

1. **Passerelle.** Choisissez « MyElectricalData V2 ». Les deux autres
   choix (MyElectricalData V1 et EnedisGateway) sont conservés pour les
   installations anciennes.
2. **Identifiants et tarif.** Saisissez le Client ID, le Client Secret, le
   numéro de PDL et le prix du kWh. Les identifiants sont vérifiés auprès
   de la passerelle à la validation. En tarif de base, laissez la case
   « Mon contrat a des heures creuses » désactivée, la configuration
   s'arrête là.
3. **Heures creuses.** Cet écran n'apparaît que si la case est activée. Il
   demande le prix des heures creuses et, si besoin, vos plages. Laissez
   les plages vides pour utiliser celles de votre contrat Enedis, ou
   saisissez-les librement, par exemple `22:30-06:30` ou
   `01:00-07:00, 12:30-14:30`.

Le prix accepte une virgule ou un point. Pour modifier ces réglages plus
tard, ouvrez l'intégration et cliquez sur la roue dentée. Le numéro de PDL
n'est pas modifiable. Pour en changer, supprimez l'entrée et recréez-la.

## La carte

L'intégration fournit sa propre carte. Après l'installation, rechargez la
page du navigateur, modifiez un tableau de bord, cliquez sur « Ajouter une
carte » et cherchez « MyEnedis ». En YAML :

```yaml
type: custom:myenedis-card
entity: sensor.myenedis_<PDL>
```

La carte reprend les couleurs du thème actif. Chaque bloc s'active ou se
masque depuis l'éditeur.

<p align="center">
  <img src="img/carte-complete.png" alt="Carte MyEnedis avec tous les blocs" width="420">
  <img src="img/carte-euros.png" alt="Carte MyEnedis, historique en euros" width="420">
</p>

| Option | Bloc | Par défaut |
| --- | --- | --- |
| `show_title`, `title` | Titre | affiché, « Électricité » |
| `show_icon` | Icône du compteur | affichée |
| `show_yesterday` | Consommation de la dernière journée | affichée |
| `show_cost` | Coût de la dernière journée | affiché |
| `show_trends` | Évolutions par rapport à la veille, la semaine, le mois, l'année | affichées |
| `show_history` | Historique des sept derniers jours | affiché |
| `history_mode` | Historique en `kwh` ou en `cost` (euros) | `kwh` |
| `show_history_split` | Heures pleines et creuses dans l'historique | masqué |
| `show_periods` | Totaux de la semaine, du mois et de l'année | affichés |
| `show_split` | Répartition heures pleines et creuses de la journée | masquée |
| `show_contract` | Puissance souscrite et puissance maximale | masqué |
| `show_pdl` | Numéro de PDL (avec le bloc contrat) | masqué |
| `show_price` | Prix du kWh | masqué |
| `show_ecowatt` | Signal EcoWatt des heures à venir | masqué |
| `show_tempo` | Couleurs Tempo | masqué |
| `show_status` | Date des données et messages d'erreur | affiché |

Les capteurs EcoWatt, Tempo et de prix sont trouvés automatiquement à
partir du capteur principal. Les options `ecowatt_entity`, `tempo_entity`
et `price_entity` permettent d'en désigner d'autres.

Quand une journée manque, la carte affiche une barre hachurée plutôt qu'un
zéro. Une évolution ou un total qui ne peut pas être calculé de façon
fiable n'est pas affiché.

<p align="center">
  <img src="img/carte-manquant.png" alt="Carte MyEnedis avec des journées non publiées" width="420">
</p>

La carte [content-card-linky](https://github.com/saniho/content-card-linky)
reste utilisable. Pour qu'elle reconnaisse la passerelle V2, l'attribut
`serviceEnedis` du capteur principal est présenté comme `myElectricalData`.
Le service réellement utilisé figure dans l'attribut `passerelle`.

## Tableau Énergie

Trois capteurs sont prévus pour le tableau Énergie de Home Assistant.

| Capteur | Rôle |
| --- | --- |
| `myEnedis.compteur.<PDL>` | Énergie consommée en kWh. Chaque journée publiée par Enedis y est ajoutée une seule fois. |
| `myEnedis.compteur.cout.<PDL>` | Coût cumulé en euros, calculé avec les prix de la configuration et la part d'heures creuses de chaque journée. |
| `myEnedis.prix.<PDL>` | Prix du kWh en vigueur (heures pleines ou creuses selon l'heure). |

Dans Paramètres > Tableaux de bord > Énergie, ajoutez une consommation
réseau, choisissez `myEnedis.compteur.<PDL>`, puis dans « Suivi des coûts »
sélectionnez « Utiliser une entité de suivi des coûts totaux » avec
`myEnedis.compteur.cout.<PDL>`. Le prix n'a ainsi pas à être saisi une
seconde fois.

À savoir.

- Le compteur démarre à zéro à l'installation et ne rattrape pas
  l'historique, pour ne pas créer une barre artificielle le premier jour.
- Enedis publiant les données le lendemain, la consommation d'une journée
  apparaît dans le tableau à la date de sa publication, soit un jour plus
  tard.
- Si Home Assistant reste arrêté plus de sept jours, les journées plus
  anciennes ne sont pas rattrapées.
- N'ajoutez qu'une seule source de consommation. Les capteurs
  `myEnedis.energy.<PDL>` et `myEnedis.energy.Hours.<PDL>` du projet
  d'origine restent disponibles mais ne doivent pas être cumulés avec le
  compteur.

## Capteurs

Pour chaque point de livraison, `<PDL>` étant son numéro.

| Capteur | Contenu |
| --- | --- |
| `myEnedis.<PDL>` | Capteur principal. Son état est la consommation de la dernière journée publiée, ses attributs alimentent la carte. |
| `myEnedis.cost.yesterday.<PDL>` | Coût de la dernière journée. |
| `myEnedis.history.<PDL>.ALL`, `.HP`, `.HC` | Consommation d'une journée passée, au total et par plage tarifaire. |
| `myEnedis.<PDL>.production` | Production, pour les sites qui injectent. |
| `myEnedis.<PDL>.EcoWatt` | Signal EcoWatt des prochaines heures. |
| `myEnedis.<PDL>.Tempo` | Couleur Tempo du jour et des jours suivants. |
| `myEnedis.compteur.<PDL>`, `myEnedis.compteur.cout.<PDL>`, `myEnedis.prix.<PDL>` | Capteurs du tableau Énergie, décrits plus haut. |
| `myEnedis.energy.<PDL>`, `myEnedis.energy.Hours.<PDL>`, `myEnedis.energy.Hours.cost.<PDL>` | Capteurs du projet d'origine, conservés pour compatibilité. |

Deux attributs du capteur principal sont utiles pour les automatisations.
`yesterdayDate` donne la journée réellement affichée, et
`donnees_conservees` vaut vrai quand le capteur montre sa dernière valeur
connue faute de donnée plus récente.

## Fonctionnement et quotas

- Enedis publie les données d'une journée le lendemain, en général dans la
  matinée. Une donnée absente tôt le matin est normale.
- L'intégration interroge la passerelle une fois par jour, à une heure
  tirée au hasard entre 9 h 30 et 15 h 30, puis réessaie jusqu'à 23 h 30
  en cas d'échec. Elle se limite à 50 appels par jour.
- Pour forcer une mise à jour, allez dans Outils de développement >
  Événements et déclenchez l'événement `update_enedis`. Une mise à jour
  forcée consomme une quinzaine d'appels. Une nouvelle demande est ignorée
  pendant dix minutes.
- La passerelle interroge Enedis avec un quota partagé entre tous ses
  utilisateurs. Quand ce quota est atteint, elle indique une heure de
  reprise. L'intégration attend cette heure sans faire d'appel et l'affiche
  sur la carte. Forcer une mise à jour pendant ce temps ne sert à rien.
- Les réponses sont mises en cache dans le dossier
  `custom_components/myenedis/myEnedis/<PDL>/`.

## En cas de problème

| Message | Signification |
| --- | --- |
| Identifiants refusés | Client ID ou Client Secret erroné. Régénérez le secret sur le site de la passerelle si vous l'avez perdu. |
| Données pas encore publiées par Enedis | La journée demandée n'est pas disponible. La carte garde la dernière journée connue, la suivante arrivera dans la journée. |
| Quota Enedis atteint, reprise prévue vers… | La passerelle a atteint sa limite auprès d'Enedis. L'intégration attend l'heure indiquée. |
| Quota de la passerelle atteint | Le quota de votre compte MyElectricalData est épuisé pour la journée. Il est remis à zéro à minuit UTC. |
| Plafond d'appels de l'intégration atteint | La limite de 50 appels par jour est atteinte, le plus souvent après plusieurs mises à jour forcées. |
| Passerelle injoignable | Problème de réseau ou passerelle indisponible. L'intégration réessaiera seule. |

Pour obtenir des journaux détaillés, ouvrez l'intégration, puis dans le
menu choisissez « Activer la journalisation de débogage ». Reproduisez le
problème, désactivez la journalisation et le fichier se télécharge. Vous
pouvez aussi lancer cette action depuis Outils de développement > Actions.

```yaml
action: logger.set_level
data:
  myEnedis: debug
```

Les jetons et secrets sont masqués dans ces journaux. Vérifiez tout de même
qu'ils ne contiennent rien de personnel avant de les publier, votre numéro
de PDL y apparaît.

Les problèmes se signalent dans
l'[onglet Issues](https://github.com/lyes-belhadj/myenedis/issues) de ce
dépôt. Le [fil de discussion du forum HACF](https://forum.hacf.fr/t/sensor-pour-enedis-apienedis/935)
concerne le projet d'origine.

## Limites connues

- Cette version a été vérifiée par des tests automatiques et sur une seule
  installation réelle, en tarif de base. Les contrats avec heures creuses,
  Tempo et la production n'ont été testés qu'en simulation.
- L'icône de l'intégration ne s'affiche qu'à partir de Home Assistant
  2026.3.
- Les données arrivent avec un jour de retard, ce qui tient à Enedis et non
  à l'intégration.
- Le tableau de bord Énergie peut afficher un avertissement sur la classe
  d'état des capteurs hérités du projet d'origine.
- La passerelle EnedisGateway a été annoncée comme arrêtée par l'auteur
  d'origine. Le choix est conservé mais n'a pas été testé.

## Historique des versions

**3.2.0** Carte Lovelace fournie avec l'intégration, avec blocs activables
et éditeur visuel. Après un refus de quota, l'intégration attend l'heure de
reprise indiquée par la passerelle et l'affiche.

**3.1.0** Trois capteurs pour le tableau Énergie (compteur d'énergie, coût
cumulé, prix du kWh), qui évitent de ressaisir le prix. Délai de dix minutes
entre deux mises à jour forcées.

**3.0.1** Les capteurs conservent leur dernière valeur connue tant qu'Enedis
n'a pas publié la journée de la veille, au lieu de retomber à zéro (carte
vide chaque nuit, historique en « donnée indisponible »). Le cumul d'énergie
ne produit plus de consommation négative dans le tableau Énergie, ni lors
d'une absence de données, ni au 1er janvier. Message lisible quand une
journée n'est pas encore publiée.

**3.0.0** Domaine renommé en `myenedis` et dossier renommé en `myenedis`,
pour l'installation par lien GitHub et l'affichage de l'icône. Reprise
automatique des installations existantes, capteurs et historique conservés.

**2.8.1** Prix et plages des heures creuses déplacés sur un écran affiché
seulement si le contrat en comporte. Dossier d'images de l'intégration.

**2.8.0** Formulaire de configuration refait, champs Client ID et Client
Secret séparés, vérification des identifiants, messages d'erreur lisibles
sur la carte, jeton V1 masqué dans les journaux, corrections diverses.

**2.7.0** Prise en charge de la passerelle MyElectricalData V2. Corrections
pour Home Assistant 2025.12 et suivants.

<details>
  <summary><b>Versions du projet d'origine (jusqu'à 2.2.0)</b></summary>

**2.2.0** activation de myElectricData & du production sensor

**2.0.3.0** preparation pour myElectricData & corrections mineures

**ajout de la possibilité d'utiliser myElectricData d'ici peu**

Attention le service enedisGateway sera desactivé en mai 2023, mais myElectricData prendra la releve.

Pensez à vous enregistrer sur https://www.myelectricaldata.fr/

ps : le token myelectridata n'est pas compatible avec celui de enedsgateway ...

**1.2.0.0** refactoring du code

**suppression de la configuration possible par le fichier yaml, uniquement
possible via l'integration**

heures creuses disponible dans l'interface de l'integration

**1.1.2.2** possibilité de forcer ses propres horaires dans le yaml(
differentes de celles de enedis)

tag heures_creuses

Possibilité de forcer l'absence de HC/HP, meme si Enedis en fournit

tag heuresCreusesON

dans l'integration yaml et via flow, possibilité de forcer l'absence de
HC/HP

`heuresCreusesON: False`

**1.1.0.0**

nouvelle version, permettant l'integration via flow

**1.0.4.0**

gestion de contrat recent, correction calcul de monté si relevé compteur
par tranche de 10 minutes, 30 minutes

attention le nom du sensor contiendra maintenant le numéro de PDL( cela
permet de piloter plusieurs compteurs )

**1.0.2.5**

state general du sensor converti en Kwh

correction de bugs

**1.0.2.4**

add Unit of measurement

**1.0.2.3**

correction bug

**1.0.2.2**

ajout de la gestion des heures HC/HP, pour cela indiquer dans votre sensor
yalm les tranches horaires

ajout gestion du calcul du prix sur la veille

**changement du nom du sensor dans le sensor.yaml, myEnedis remplace
apiEnedis**

**1.0.2.0**

integration à HACS

**changement du nom du sensor dans le sensor.yaml, myEnedis remplace
apiEnedis** **1.0.1.2**

Delay est maintenant facultatif dans sensor.yaml

ajout de la consmmation last week, and current week

**1.0.1.1**

gestion des contrats de moins de 2 ans

remonté d'un statut indiquant l'erreur remonté par la gateway s'il y a
erreur

**1.0.1.0**

ajout de la remontée yesterday au niveau du state pour permettre
l'utilisation par certaines card( graphique par exemple )

**1.0.0.0**

premiere version

</details>
