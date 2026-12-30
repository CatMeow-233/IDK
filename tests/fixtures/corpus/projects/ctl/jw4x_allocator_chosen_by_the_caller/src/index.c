#include "index.h"
#include <stdlib.h>
int no_memory;
void *checked(size_t size)
{
    void *block = malloc(size);
    if (block == NULL)
        no_memory = 1;
    return block;
}
int index_add(struct index *index, int key, int number)
{
    struct entry **link = &index->root;
    while (*link != NULL && (*link)->key != key)
        link = key < (*link)->key ? &(*link)->left : &(*link)->right;
    if (*link == NULL) {
        struct entry *entry = index->allocate(sizeof *entry);
        if (entry == NULL)
            return 0;
        entry->key = key;
        entry->lines = NULL;
        entry->left = entry->right = NULL;
        *link = entry;
    }
    struct line *line = index->allocate(sizeof *line);
    if (line == NULL)
        return 0;
    line->number = number;
    line->next = (*link)->lines;
    (*link)->lines = line;
    return 1;
}
int index_count(const struct index *index, int key)
{
    const struct entry *entry = index->root;
    while (entry != NULL && entry->key != key)
        entry = key < entry->key ? entry->left : entry->right;
    int count = 0;
    for (const struct line *line = entry == NULL ? NULL : entry->lines; line != NULL; line = line->next)
        count++;
    return count;
}
static void release(struct entry *entry)
{
    if (entry == NULL)
        return;
    release(entry->left);
    release(entry->right);
    while (entry->lines != NULL) {
        struct line *next = entry->lines->next;
        free(entry->lines);
        entry->lines = next;
    }
    free(entry);
}
void index_free(struct index *index)
{
    release(index->root);
    index->root = NULL;
}
