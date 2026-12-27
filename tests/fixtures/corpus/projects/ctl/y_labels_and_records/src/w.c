#include "w.h"
#include <string.h>
static int by_title(const void *one, const void *other)
{
    return strcmp(one, other);
}
static const char *least(const char *const *labels, int count, int (*compare)(const void *, const void *))
{
    const char *first = labels[0];
    for (int i = 1; i < count; i++) {
        if (compare(labels[i], first) < 0) {
            first = labels[i];
        }
    }
    return first;
}
int w_sort(struct w_shelf *shelf, const char *title)
{
    struct w_entry entries[3], *head = NULL;
    const char *labels[3];
    strcpy(shelf->books[0].title, title);
    for (int i = 0; i < 3; i++) {
        struct w_book *book = &shelf->books[i];
        labels[i] = book->title;
        entries[i] = (struct w_entry){book, book->title, head};
        head = &entries[i];
    }
    for (struct w_entry *entry = head; entry != NULL; entry = entry->next) {
        strcpy(((struct w_book *)entry->book)->place, "shelf");
    }
    struct w_book kept;
    memcpy(&kept, head->book, sizeof kept);
    memmove(head->next->book, head->book, sizeof kept);
    int same = strcmp(head->label, head->next->label) == 0;
    const char *first = least(labels, 3, by_title);
    struct { struct w_shelf *shelf; struct w_book *front; } view = {shelf, shelf->books};
    strcpy(view.shelf->owner, "library");
    view.front->year = 0;
    return same && strcmp(first, kept.title) <= 0 ? shelf->count : -1;
}
