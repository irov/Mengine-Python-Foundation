from Foundation.Providers.BaseProvider import BaseProvider


class AchievementsProvider(BaseProvider):
    s_allowed_methods = [
        "incrementAchievement",
        "setAchievementProgress",
        "unlockAchievement",
        "showAchievements",
    ]

    @staticmethod
    def incrementAchievement(achievement_id, steps):
        if steps is not None and steps < 1:
            Trace.log("Provider", 0, "ValueError: steps cannot be a positive value (not {})".format(steps))
            return False

        return AchievementsProvider._call("incrementAchievement", achievement_id, steps)

    @staticmethod
    def setAchievementProgress(achievement_id, current_step, total_steps):
        """ do things inside provider (increment or unlock) """
        return AchievementsProvider._call("setAchievementProgress", achievement_id, current_step, total_steps)

    @staticmethod
    def unlockAchievement(achievement_id):
        return AchievementsProvider._call("unlockAchievement", achievement_id)

    @staticmethod
    def showAchievements():
        return AchievementsProvider._call("showAchievements")
