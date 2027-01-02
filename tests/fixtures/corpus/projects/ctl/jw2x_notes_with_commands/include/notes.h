#ifndef NOTES_H
#define NOTES_H
struct note { int number; char text[6]; struct note *next; };
struct notes { struct note *first; int last_number; };
typedef int (*command)(struct notes *notes, const char *argument);
typedef int (*test)(const struct note *note, int number);
int run_command(struct notes *notes, const char *name, const char *argument);
int remove_if(struct notes *notes, test wrong, int number);
int length(const struct notes *notes);
#endif
