#ifndef W_H
#define W_H
struct entry { char mark[4]; int seen; char word[8]; };
void mark_entry(struct entry *entry);
#endif
