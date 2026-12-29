"""Answer capacity questions on the Windows user volume without writing files."""
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
import re
import shutil

UNITS={"mb":10**6,"gb":10**9,"tb":10**12,"mib":2**20,"gib":2**30,"tib":2**40}
SIZE=r"(\d{1,6}(?:\.\d{1,4})?)\s*([mgt]i?b)"
ITEM=r"(?:videos?|movies?|files?|backups?|photos?|recordings?|downloads?|archives?|projects?)"

def capacity(text):
    q=" ".join(text.casefold().split()).rstrip(".?!")
    match=re.fullmatch(
        r"(?:(how many)|can (?:i|we) (?:fit|save|download|store|copy)|"
        r"(?:do i have|is there) enough (?:disk )?(?:space|storage) for|will) "
        r"(?:(?:a|an|one) |(\d{1,5}) (?:x )?)?"+SIZE+r"(?: "+ITEM+r")?"
        r"(?: each)?(?: can (?:i|we) (?:fit|store|save|download)| (?:fit|will fit))?"
        r"(?: on (?:my|this|the) (?:computer|laptop|pc|drive|disk))?"
        r"(?: (?:while keeping|leaving|keeping|with) "+SIZE+r" (?:free|spare))?",q)
    if not match:
        return
    many,count,amount,unit,reserve,ru=match.groups()
    if many and count:
        return
    each=int((Decimal(amount)*UNITS[unit]).to_integral_value(rounding=ROUND_CEILING))
    minimum=int(Decimal(reserve)*UNITS[ru]) if reserve else 0
    total=each*int(count or 1)
    if not total:
        return "Use a positive file size and count."
    volume=Path.home().anchor
    try:
        free=shutil.disk_usage(volume).free
    except OSError:
        return "I couldn’t read free space on your Windows drive."
    available=max(free-minimum,0)
    context=f"{volume} has {free/2**30:.2f} GiB free."
    if reserve:
        context+=f" I reserved {reserve} {ru.upper()} in the calculation."
    if many:
        result=f"Up to {available//each:,} at {amount} {unit.upper()} each."
    elif total<=available:
        result=f"Yes. You’d have {(free-total)/2**30:.2f} GiB free afterward."
    else:
        gap=(total+minimum-free)/2**30
        result=f"No. You need {gap:.2f} GiB more." if gap>=.01 else "No. You’re short by less than 0.01 GiB."
    return f"{result} {context} This estimate excludes temporary files. No files were transferred."
