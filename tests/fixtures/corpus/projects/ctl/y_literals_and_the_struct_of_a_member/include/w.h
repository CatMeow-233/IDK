#ifndef W_H
#define W_H
#include <stddef.h>
struct w_entry { int used; char word[4]; char answer[8]; };
struct w_text { size_t length; char data[4]; };
#define W_ENTRY_OF(at) ((struct w_entry *)((char *)(at) - offsetof(struct w_entry, word)))
int w_answer(struct w_entry *entry, const char *word);
void w_forget(char *word);
size_t w_text_length(const char *data);
#endif
