#include "w.h"
#include <string.h>
int w_answer(struct w_entry *entry, const char *word)
{
    int is_yes = strcmp(word, (struct w_text){3, "yes"}.data) == 0;
    const char *answer = (const char[2][4]){"no", "yes"}[is_yes];
    strncpy(entry->word, word, sizeof entry->word - 1);
    strcat(strcpy(entry->answer, answer), (char[4]){is_yes ? '!' : '.'});
    entry->used++;
    return (int)strlen((const char[2][4]){"no", "yes"}[is_yes]);
}
void w_forget(char *word)
{
    struct w_entry *entry = W_ENTRY_OF(word);
    memset(entry, 0, sizeof *entry);
}
size_t w_text_length(const char *data)
{
    struct w_text text = {0, ""}, copy;
    strncpy(text.data, data, sizeof text.data - 1);
    char *at = text.data;
    const struct w_text *whole = (const struct w_text *)(at - offsetof(struct w_text, data));
    text.length = strlen(at);
    memcpy(&copy, whole, sizeof copy);
    return copy.length;
}
