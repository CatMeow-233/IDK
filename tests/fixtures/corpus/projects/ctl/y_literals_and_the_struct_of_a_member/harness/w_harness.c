#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char word[4] = {0};
    for (int i = 0; i < 3; i++)
        word[i] = (char)nondet_char();
    struct w_entry entry = {0, "", ""};
    int length = w_answer(&entry, word);
    LEANC_REACH("answered");
    assert(entry.used == 1 && strcmp(entry.word, word) == 0);
    assert(length == (strcmp(word, "yes") == 0 ? 3 : 2) && entry.answer[length + 1] == 0);
    assert(w_text_length(word) == strlen(word));
    char *found = entry.word;
    struct w_entry *whole = W_ENTRY_OF(found);
    memset(whole, 0, sizeof *whole);
    assert(entry.used == 0 && entry.answer[0] == 0);
    entry.used = 1;
    w_forget(entry.word);
    assert(entry.used == 0);
    return 0;
}
