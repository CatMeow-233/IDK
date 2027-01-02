#include "notes.h"
#include <stdlib.h>
#include <string.h>
static int has_number(const struct note *note, int number) { return note->number == number; }
static int any_note(const struct note *note, int number)
{
    (void)number;
    return note != NULL;
}
static int add(struct notes *notes, const char *text)
{
    struct note *note = malloc(sizeof *note);
    if (note == NULL)
        return -1;
    strncpy(note->text, text, sizeof note->text - 1);
    note->text[sizeof note->text - 1] = 0;
    note->number = ++notes->last_number;
    note->next = notes->first;
    notes->first = note;
    return note->number;
}
static int delete(struct notes *notes, const char *argument) { return remove_if(notes, has_number, atoi(argument)); }
static int clear(struct notes *notes, const char *argument)
{
    (void)argument;
    return remove_if(notes, any_note, 0);
}
static const struct { const char *name; command run; } commands[] = {{"add", add}, {"del", delete}, {"clear", clear}};
int run_command(struct notes *notes, const char *name, const char *argument)
{
    for (size_t i = 0; i < sizeof commands / sizeof commands[0]; i++)
        if (strcmp(commands[i].name, name) == 0)
            return commands[i].run(notes, argument);
    return -1;
}
