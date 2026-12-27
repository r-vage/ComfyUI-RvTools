from .danbooru_prompt_forge import TextDanbooruPromptForge
from .de_duplicate import TextDeDuplicate
from .multiline import TextMultiline
from .prompt_review import TextPromptReview
from .prompt_styler import TextPromptStyler
from .read_prompt_files import TextReadPromptFiles
from .save_prompt import TextSavePrompt
from .smart_prompt import TextSmartPrompt
from .wildcard_processor_list import TextWildcardProcessorList

NODES = (
    TextDanbooruPromptForge,
    TextDeDuplicate,
    TextMultiline,
    TextPromptReview,
    TextPromptStyler,
    TextReadPromptFiles,
    TextSavePrompt,
    TextSmartPrompt,
    TextWildcardProcessorList,
)
