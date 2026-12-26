#include "w.h"
#include <stdio.h>
#include <string.h>
static void put(char *all, int row, const char *name)
{
    strcpy(all + 8 * row, name);
}
static struct w_member *next(struct w_team *team)
{
    return team->members + team->count;
}
static int find(const struct w_member *members, int count, const char *name)
{
    int at = 0;
    while (at < count && strcmp(members[at].name, name) != 0) {
        at++;
    }
    return at;
}
static void clear(char (*names)[8], int from)
{
    memset(names[from], 0, (size_t)(3 - from) * sizeof names[0]);
}
int w_add(struct w_team *team, const char *name)
{
    clear(team->names, team->count);
    for (int i = 0; i < 3; i++) {
        put(&team->names[0][0], i, name);
        ((unsigned char *)team->cells)[2 * i + 1] = 1;
    }
    if (find(team->members, team->count, name) < team->count || team->count == 3) {
        return team->count;
    }
    snprintf(next(team)->name, sizeof team->members[0].name, "%s", name);
    (&team->members[0])[team->count].age = 1;
    return ++team->count;
}
