import React, { useState, useEffect } from 'react';
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  ScrollView,
  Alert,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, router } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { useUserStore } from '../store/userStore';
import { apiService } from '../services/api';
import { FirefliesContact, ContactProfile } from '../types';
import { LoadingOverlay } from '../components/LoadingOverlay';
import { Colors, Spacing, Typography } from '../constants/design';

function formatDuration(seconds: number): string {
  const hours = Math.floor(seconds / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  if (hours > 0) return `${hours}h ${mins}m`;
  return `${mins}m`;
}

function formatDate(dateValue: string | number | undefined): string {
  if (!dateValue) return 'Unknown';
  try {
    const d = typeof dateValue === 'number' ? new Date(dateValue) : new Date(dateValue);
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
  } catch {
    return 'Unknown';
  }
}

function getStrengthLabel(label: string): { text: string; color: string } {
  switch (label) {
    case 'strong': return { text: 'Strong Connection', color: '#6B8E76' };
    case 'moderate': return { text: 'Moderate Connection', color: Colors.accent };
    case 'light': return { text: 'Light Connection', color: Colors.accentLight };
    default: return { text: 'Acquaintance', color: Colors.text.tertiary };
  }
}

export default function ContactProfileScreen() {
  const { contactId, contactName } = useLocalSearchParams<{ contactId: string; contactName: string }>();
  const user = useUserStore((state) => state.user);
  const [contact, setContact] = useState<FirefliesContact | null>(null);
  const [profile, setProfile] = useState<ContactProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [buildingProfile, setBuildingProfile] = useState(false);

  useEffect(() => {
    if (user && contactId) loadContact();
  }, [user, contactId]);

  const loadContact = async () => {
    if (!user || !contactId) return;
    setLoading(true);
    try {
      const [contactData, profileData] = await Promise.all([
        apiService.getContactDetail(user.id, contactId),
        apiService.getContactProfile(user.id, contactId),
      ]);
      setContact(contactData);
      if (profileData.profile) {
        setProfile(profileData.profile);
      }
    } catch (error) {
      console.error('Failed to load contact:', error);
    } finally {
      setLoading(false);
    }
  };

  const handleBuildProfile = async () => {
    if (!user || !contactId) return;
    setBuildingProfile(true);
    try {
      const result = await apiService.buildContactProfile(user.id, contactId);
      if (result.success) {
        setProfile(result.profile);
      }
    } catch (error) {
      Alert.alert('Error', 'Failed to generate profile. Need more conversation data.');
    } finally {
      setBuildingProfile(false);
    }
  };

  const handleWarmIntro = () => {
    if (!user) return;
    // Navigate to intro flow - for now show an alert with context
    Alert.alert(
      'Warm Introduction',
      `This will help you introduce ${contactName} to someone in your ChekInn network. Navigate to Connections to find the right match.`,
      [
        { text: 'Got it', style: 'default' },
        {
          text: 'Go to Connections',
          onPress: () => router.push('/intros'),
        },
      ]
    );
  };

  if (!user) return null;

  const strength = profile?.relationship_strength;
  const strengthInfo = strength ? getStrengthLabel(strength.label) : null;

  return (
    <SafeAreaView style={styles.container} edges={['bottom']}>
      <ScrollView contentContainerStyle={styles.scrollContent}>
        {/* Profile Header */}
        <View style={styles.header}>
          <View style={[styles.avatarLarge, strengthInfo && { borderColor: strengthInfo.color }]}>
            <Text style={styles.avatarLargeText}>
              {(contactName || 'U').charAt(0).toUpperCase()}
            </Text>
          </View>
          <Text style={styles.name}>{contactName}</Text>
          {profile?.profile.likely_role && profile.profile.likely_role !== 'Unknown' && (
            <Text style={styles.role}>{profile.profile.likely_role}</Text>
          )}
          {strengthInfo && (
            <View style={[styles.strengthBadge, { backgroundColor: strengthInfo.color + '20' }]}>
              <View style={[styles.strengthDot, { backgroundColor: strengthInfo.color }]} />
              <Text style={[styles.strengthText, { color: strengthInfo.color }]}>
                {strengthInfo.text} ({strength!.score}/100)
              </Text>
            </View>
          )}
        </View>

        {/* Meeting Stats */}
        {contact && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>Conversation History</Text>
            <View style={styles.statsGrid}>
              <View style={styles.statBox}>
                <Text style={styles.statBoxNumber}>{contact.meeting_count}</Text>
                <Text style={styles.statBoxLabel}>Meetings</Text>
              </View>
              <View style={styles.statBox}>
                <Text style={styles.statBoxNumber}>{formatDuration(contact.total_duration_seconds)}</Text>
                <Text style={styles.statBoxLabel}>Total Time</Text>
              </View>
              <View style={styles.statBox}>
                <Text style={styles.statBoxNumber}>{(contact.word_count / 1000).toFixed(1)}k</Text>
                <Text style={styles.statBoxLabel}>Words Spoken</Text>
              </View>
            </View>
            <View style={styles.dateRow}>
              <Text style={styles.dateLabel}>First met: {formatDate(contact.first_meeting_date)}</Text>
              <Text style={styles.dateLabel}>Last spoke: {formatDate(contact.last_meeting_date)}</Text>
            </View>
          </View>
        )}

        {/* Relationship Strength Breakdown */}
        {strength && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>Relationship Strength</Text>
            {Object.entries(strength.breakdown).map(([key, value]) => (
              <View key={key} style={styles.strengthRow}>
                <Text style={styles.strengthRowLabel}>
                  {key.charAt(0).toUpperCase() + key.slice(1)}
                </Text>
                <View style={styles.strengthBarBg}>
                  <View
                    style={[
                      styles.strengthBarFill,
                      { width: `${(value / 30) * 100}%`, backgroundColor: strengthInfo?.color || Colors.accent },
                    ]}
                  />
                </View>
                <Text style={styles.strengthRowValue}>{value}</Text>
              </View>
            ))}
          </View>
        )}

        {/* AI-Generated Profile */}
        {profile ? (
          <>
            <View style={styles.section}>
              <Text style={styles.sectionTitle}>About {contactName}</Text>
              <Text style={styles.bodyText}>{profile.profile.summary}</Text>
            </View>

            {profile.profile.expertise_areas.length > 0 && (
              <View style={styles.section}>
                <Text style={styles.sectionTitle}>Expertise Areas</Text>
                <View style={styles.tagsWrap}>
                  {profile.profile.expertise_areas.map((area, i) => (
                    <View key={i} style={styles.tag}>
                      <Text style={styles.tagText}>{area}</Text>
                    </View>
                  ))}
                </View>
              </View>
            )}

            <View style={styles.section}>
              <Text style={styles.sectionTitle}>What They Bring to the Table</Text>
              <Text style={styles.bodyText}>{profile.profile.what_they_bring}</Text>
            </View>

            {profile.profile.conversation_topics.length > 0 && (
              <View style={styles.section}>
                <Text style={styles.sectionTitle}>Frequent Topics</Text>
                {profile.profile.conversation_topics.map((topic, i) => (
                  <View key={i} style={styles.topicRow}>
                    <View style={styles.topicBullet} />
                    <Text style={styles.topicText}>{topic}</Text>
                  </View>
                ))}
              </View>
            )}

            <View style={styles.section}>
              <Text style={styles.sectionTitle}>Communication Style</Text>
              <Text style={styles.bodyText}>{profile.profile.communication_style}</Text>
            </View>

            <View style={styles.section}>
              <Text style={styles.sectionTitle}>Intro Value</Text>
              <Text style={styles.bodyText}>{profile.profile.potential_intro_value}</Text>
              <View style={styles.introContextBox}>
                <Ionicons name="chatbubble-ellipses-outline" size={16} color={Colors.accent} />
                <Text style={styles.introContextText}>
                  {profile.profile.suggested_context_for_intro}
                </Text>
              </View>
            </View>
          </>
        ) : (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>AI Profile</Text>
            <Text style={styles.bodyText}>
              Generate an AI-powered profile to understand what {contactName} does, what they bring to the table, and how to make warm introductions.
            </Text>
            <TouchableOpacity
              style={styles.buildButton}
              onPress={handleBuildProfile}
              disabled={buildingProfile}
            >
              {buildingProfile ? (
                <Text style={styles.buildButtonText}>Analyzing conversations...</Text>
              ) : (
                <>
                  <Ionicons name="sparkles-outline" size={18} color="#FFFFFF" />
                  <Text style={styles.buildButtonText}>Generate Profile</Text>
                </>
              )}
            </TouchableOpacity>
          </View>
        )}

        {/* Meeting Titles */}
        {contact && contact.meeting_titles.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>Recent Meetings</Text>
            {contact.meeting_titles.slice(0, 8).map((title, i) => (
              <View key={i} style={styles.meetingRow}>
                <Ionicons name="videocam-outline" size={14} color={Colors.text.tertiary} />
                <Text style={styles.meetingTitle} numberOfLines={1}>{title}</Text>
              </View>
            ))}
          </View>
        )}

        {/* Action Buttons */}
        <View style={styles.actionsSection}>
          {profile && (
            <TouchableOpacity style={styles.warmIntroButton} onPress={handleWarmIntro}>
              <Ionicons name="hand-right-outline" size={18} color={Colors.accent} />
              <Text style={styles.warmIntroButtonText}>Make a Warm Intro</Text>
            </TouchableOpacity>
          )}
          {profile && (
            <TouchableOpacity style={styles.refreshButton} onPress={handleBuildProfile} disabled={buildingProfile}>
              <Ionicons name="refresh-outline" size={16} color={Colors.text.secondary} />
              <Text style={styles.refreshButtonText}>Refresh Profile</Text>
            </TouchableOpacity>
          )}
        </View>
      </ScrollView>

      <LoadingOverlay visible={loading} message="Loading contact..." />
      <LoadingOverlay visible={buildingProfile} message="Analyzing conversation patterns..." />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: Colors.background,
  },
  scrollContent: {
    padding: Spacing.screenPadding,
    paddingBottom: 40,
  },
  header: {
    alignItems: 'center',
    backgroundColor: '#FFFFFF',
    borderRadius: 16,
    padding: 24,
    marginBottom: 12,
  },
  avatarLarge: {
    width: 80,
    height: 80,
    borderRadius: 40,
    backgroundColor: Colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 3,
    borderColor: Colors.accent,
    marginBottom: 14,
  },
  avatarLargeText: {
    fontSize: 32,
    fontWeight: Typography.weights.semibold as any,
    color: Colors.text.primary,
  },
  name: {
    fontSize: Typography.sizes.headline,
    fontWeight: Typography.weights.semibold as any,
    color: Colors.text.primary,
    marginBottom: 4,
  },
  role: {
    fontSize: Typography.sizes.helper,
    color: Colors.text.secondary,
    marginBottom: 12,
  },
  strengthBadge: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 20,
    gap: 6,
  },
  strengthDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
  },
  strengthText: {
    fontSize: Typography.sizes.label,
    fontWeight: Typography.weights.medium as any,
  },
  section: {
    backgroundColor: '#FFFFFF',
    borderRadius: 12,
    padding: 16,
    marginBottom: 12,
  },
  sectionTitle: {
    fontSize: Typography.sizes.base,
    fontWeight: Typography.weights.semibold as any,
    color: Colors.text.primary,
    marginBottom: 10,
  },
  bodyText: {
    fontSize: Typography.sizes.helper,
    color: Colors.text.secondary,
    lineHeight: Typography.sizes.helper * Typography.lineHeights.helper,
  },
  statsGrid: {
    flexDirection: 'row',
    gap: 8,
  },
  statBox: {
    flex: 1,
    backgroundColor: Colors.background,
    borderRadius: 10,
    padding: 12,
    alignItems: 'center',
  },
  statBoxNumber: {
    fontSize: Typography.sizes.subheadline,
    fontWeight: Typography.weights.semibold as any,
    color: Colors.text.primary,
  },
  statBoxLabel: {
    fontSize: Typography.sizes.label,
    color: Colors.text.tertiary,
    marginTop: 2,
  },
  dateRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginTop: 12,
  },
  dateLabel: {
    fontSize: Typography.sizes.label,
    color: Colors.text.tertiary,
  },
  strengthRow: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 8,
  },
  strengthRowLabel: {
    width: 80,
    fontSize: Typography.sizes.label,
    color: Colors.text.secondary,
  },
  strengthBarBg: {
    flex: 1,
    height: 6,
    backgroundColor: Colors.surface,
    borderRadius: 3,
    marginHorizontal: 8,
    overflow: 'hidden',
  },
  strengthBarFill: {
    height: 6,
    borderRadius: 3,
  },
  strengthRowValue: {
    width: 24,
    fontSize: Typography.sizes.label,
    color: Colors.text.tertiary,
    textAlign: 'right',
  },
  tagsWrap: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  tag: {
    backgroundColor: Colors.background,
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 16,
  },
  tagText: {
    fontSize: Typography.sizes.label,
    color: Colors.accent,
    fontWeight: Typography.weights.medium as any,
  },
  topicRow: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 6,
    gap: 8,
  },
  topicBullet: {
    width: 5,
    height: 5,
    borderRadius: 3,
    backgroundColor: Colors.accent,
  },
  topicText: {
    fontSize: Typography.sizes.helper,
    color: Colors.text.secondary,
  },
  introContextBox: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    backgroundColor: Colors.background,
    borderRadius: 10,
    padding: 12,
    marginTop: 10,
    gap: 8,
  },
  introContextText: {
    flex: 1,
    fontSize: Typography.sizes.helper,
    color: Colors.accent,
    fontStyle: 'italic',
    lineHeight: Typography.sizes.helper * Typography.lineHeights.helper,
  },
  meetingRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 6,
    gap: 8,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: Colors.surface,
  },
  meetingTitle: {
    flex: 1,
    fontSize: Typography.sizes.helper,
    color: Colors.text.secondary,
  },
  buildButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: Colors.accent,
    padding: 14,
    borderRadius: 12,
    marginTop: 14,
    gap: 8,
  },
  buildButtonText: {
    fontSize: Typography.sizes.base,
    fontWeight: Typography.weights.semibold as any,
    color: '#FFFFFF',
  },
  actionsSection: {
    gap: 8,
    marginTop: 4,
  },
  warmIntroButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#FFFFFF',
    borderWidth: 1,
    borderColor: Colors.accent,
    padding: 14,
    borderRadius: 12,
    gap: 8,
  },
  warmIntroButtonText: {
    fontSize: Typography.sizes.base,
    fontWeight: Typography.weights.medium as any,
    color: Colors.accent,
  },
  refreshButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    padding: 12,
    gap: 6,
  },
  refreshButtonText: {
    fontSize: Typography.sizes.label,
    color: Colors.text.secondary,
  },
});
