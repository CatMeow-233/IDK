#include "w.h"
#include <string.h>
static char *place(struct w_person *person, size_t length)
{
    return length < sizeof person->nick ? person->nick : person->full;
}
static void set(char *to, const char *from, size_t size)
{
    size_t i = 0;
    for (; i + 1 < size && from[i]; i++) {
        to[i] = from[i];
    }
    to[i] = 0;
}
static struct w_person *owner(char *full)
{
    return (struct w_person *)(full - offsetof(struct w_person, full));
}
static void *take(struct w_table *table, size_t size)
{
    if (size > sizeof table->pool - table->used) {
        return NULL;
    }
    void *start = table->pool + table->used;
    table->used += size;
    return start;
}
static int bytes_of(const void *data, size_t size)
{
    int sum = 0;
    for (const unsigned char *at = data; size > 0; size--) {
        sum += *at++;
    }
    return sum;
}
static int filled(short *cell, int count)
{
    for (int i = 0; i < count; i++) {
        cell[i] = (short)i;
    }
    return *(cell + count - 1);
}
int w_store(struct w_table *table, int at, const char *name)
{
    struct w_person *person = table->people;
    person += at & 1;
    size_t length = strlen(name);
    char *to = place(person, length);
    set(to, name, to == person->nick ? sizeof person->nick : sizeof person->full);
    if (length < sizeof person->nick) {
        strcpy(person->full, "short");
    }
    owner(person->full)->age = filled(&table->grid[0][0], 6);
    int *kept = take(table, sizeof *kept);
    if (kept == NULL) {
        return -1;
    }
    *kept = bytes_of(&person->age, sizeof person->age);
    return *kept + bytes_of(table->grid, sizeof table->grid) - bytes_of(table->grid[0], sizeof table->grid);
}
