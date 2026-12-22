# myEnedis, version MyElectricalData V2

Intégration Home Assistant qui récupère les données de consommation et de
production d'un compteur Linky par l'intermédiaire d'une passerelle.

## Origine du projet

Ce dépôt est un fork de [saniho/apiEnedis](https://github.com/saniho/apiEnedis).
Tout le travail de base (capteurs, calculs, historique, gestion des heures
creuses) est celui de saniho et des contributeurs du projet d'origine. Ce
fork n'est pas une version officielle et n'est pas maintenu par eux.

Il existe parce que la passerelle MyElectricalData est passée en version 2
avec un nouveau mode de connexion, que l'intégration d'origine ne gère pas.

## Ce que ce fork apporte

- La connexion à la passerelle **MyElectricalData V2**
  (www.v2.myelectricaldata.fr), avec le couple `client_id` / `client_secret`
  à la place du jeton unique. Aucun conteneur ni service supplémentaire à
  faire tourner, tout se passe dans Home Assistant.
- Un formulaire de configuration refait en plusieurs écrans, avec contrôle
  de la saisie et vérification des identifiants avant l'enregistrement.
- Des corrections pour les versions récentes de Home Assistant, dont
  l'ouverture des options qui échouait (erreur 500) depuis la version 2025.12.
- Un prix du kWh accepté avec une virgule ou un point.
- Des journaux qui ne contiennent plus ni jeton ni secret.
- Un message lisible sur la carte quand Enedis n'a pas encore publié les
  données de la veille.
- Une mise à jour forcée par l'événement `update_enedis` qui fonctionne en
  dehors de la plage horaire habituelle.

- Un domaine technique en minuscules (`myenedis`), exigé par les versions
  récentes de Home Assistant pour l'installation par lien GitHub et pour
  l'affichage de l'icône de l'intégration.

Les capteurs gardent les mêmes noms, les mêmes identifiants et les mêmes
attributs que dans le projet d'origine. Une installation existante est
reprise automatiquement, voir plus bas.

## État des tests

Cette version est récente. Elle a été vérifiée par une suite de tests
automatiques avec une passerelle simulée, puis sur une seule installation
réelle (Home Assistant 2026.12, tarif de base). Sur cette installation,
l'authentification V2 et la lecture du contrat fonctionnent. La lecture des
mesures quotidiennes réelles est en cours de validation. Les contrats avec
heures creuses, Tempo et la production n'ont été testés qu'en simulation,
de même que la reprise d'une ancienne installation.

Les retours sont bienvenus dans l'onglet Issues de ce dépôt.

## Avant de commencer

- Créez un compte sur www.v2.myelectricaldata.fr et donnez votre
  consentement Enedis pour votre point de livraison.
- Dans votre [espace client Enedis](https://mon-compte-client.enedis.fr/),
  activez l'enregistrement et la collecte de la consommation horaire.
- Relevez votre `Client ID` et votre `Client Secret` dans Paramètres > API
  de votre compte MyElectricalData. Le secret n'est affiché qu'une fois à
  sa création.
- Munissez-vous de votre numéro de PDL (14 chiffres, présent sur la facture).

## Installation

### Par lien GitHub ou avec HACS

Ajoutez le dépôt `https://github.com/lyes-belhadj/myenedis` comme dépôt
personnalisé de type « Intégration », installez puis redémarrez Home
Assistant.

### Manuellement

1. Téléchargez l'archive `myenedis.zip` de la dernière release.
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
   `01:00-07:00, 12:30-14:30`. L'ancien format
   `[['00:00','05:00'], ['22:00','24:00']]` reste accepté.

Pour modifier ces réglages plus tard, ouvrez l'intégration et cliquez sur
la roue dentée. Le numéro de PDL n'est pas modifiable. Pour en changer,
supprimez l'entrée et recréez-la.

### Passer d'une installation V1 à la V2

Ouvrez les options de l'intégration, choisissez « MyElectricalData V2 »
et saisissez vos nouveaux identifiants. Les capteurs et leur historique
sont conservés.

## Fonctionnement

- Enedis publie les données d'une journée le lendemain, en général dans la
  matinée. Une donnée absente tôt le matin est normale.
- L'intégration interroge la passerelle une fois par jour, à une heure
  tirée au hasard entre 9 h 30 et 15 h 30, puis réessaie jusqu'à 23 h 30
  en cas d'échec. Elle se limite à 50 appels par jour.
- Pour forcer une mise à jour, allez dans Outils de développement >
  Événements et déclenchez l'événement `update_enedis`. Une mise à jour
  forcée consomme une quinzaine d'appels. Une nouvelle demande est ignorée
  pendant dix minutes pour ne pas épuiser le quota de la journée.
- Les réponses sont mises en cache dans le dossier
  `custom_components/myenedis/myEnedis/<PDL>/`.

## Entités

L'intégration crée, pour chaque PDL, un capteur principal
`sensor.myenedis_<PDL>` dont les attributs alimentent la carte, ainsi que
des capteurs d'énergie, de coût, d'historique (total, heures pleines,
heures creuses), de production, Tempo et EcoWatt.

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
- N'ajoutez qu'une seule source de consommation. Les anciens capteurs
  `myEnedis.energy.<PDL>` et `myEnedis.energy.Hours.<PDL>` restent
  disponibles mais ne doivent pas être cumulés avec le compteur.

## Carte

L'intégration est compatible avec la carte
[content-card-linky](https://github.com/saniho/content-card-linky). Pour
que la carte reconnaisse la passerelle V2, l'attribut `serviceEnedis` du
capteur principal est présenté comme `myElectricalData`. Le service
réellement utilisé figure dans l'attribut `passerelle`.

## En cas de problème

| Message | Signification |
| --- | --- |
| Identifiants refusés | Client ID ou Client Secret erroné. Régénérez le secret sur le site de la passerelle si vous l'avez perdu. |
| `ADAM-ERR0123` | Enedis n'a pas encore publié les données demandées. Réessayez plus tard dans la journée. |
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

Le [fil de discussion du forum HACF](https://forum.hacf.fr/t/sensor-pour-enedis-apienedis/935)
concerne le projet d'origine et reste une bonne source d'information sur
les capteurs.

## Limites connues

- L'icône de l'intégration ne s'affiche qu'à partir de Home Assistant
  2026.3.
- Le tableau de bord Énergie peut afficher un avertissement sur la classe
  d'état de certains capteurs, hérité du projet d'origine.
- La passerelle EnedisGateway a été annoncée comme arrêtée par l'auteur
  d'origine. Le choix est conservé mais n'a pas été testé.

## Historique des versions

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
